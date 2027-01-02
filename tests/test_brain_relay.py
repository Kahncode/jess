"""What the `brain` container may ask of Jess: its model, and calls that go through `secrets`, the ledger and the limits."""

from collections.abc import AsyncIterator
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest
from httpx2 import ASGITransport, AsyncClient
from structlog.testing import capture_logs

from jess.api.brain_relay import create_relay_app
from jess.commands import Actor, execute
from jess.commands.models.choosing import SetRoleModel
from jess.commands.models.roles import Role
from jess.db.database import Database
from jess.settings import BrainSettings, JessSettings
from tests.fake_openrouter import FINDER, KEY, SEEKER, picked
from tests.model_desk import ModelDesk, model_desk

TOKEN = "shared-with-the-brain"  # noqa: S105 - invented


@pytest.fixture
async def desk(database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[ModelDesk]:
    async with model_desk(database, user_id, tmp_path) as desk:
        yield desk


@pytest.fixture
async def brain(settings: JessSettings, desk: ModelDesk, tmp_path: Path) -> AsyncIterator[AsyncClient]:
    token_file = tmp_path / "brain_token"
    token_file.write_text(f"{TOKEN}\n")
    settings = settings.model_copy(update={"brain": BrainSettings(token_file=token_file)})
    app = create_relay_app(settings, desk.database, desk.secrets)
    headers = {"authorization": f"Bearer {TOKEN}"}
    async with AsyncClient(transport=ASGITransport(app), base_url="http://embeddings:8083", headers=headers) as client:
        yield client


async def _pick(desk: ModelDesk, model: str | None) -> None:
    async with desk.database.transaction(user_id=desk.user) as session:
        await execute(
            session, SetRoleModel(role=Role.EMBEDDINGS, model=picked(model) if model else None), actor=Actor.YOU
        )


async def test_a_call_goes_with_the_key_keeps_nothing_and_is_in_the_ledger(brain: AsyncClient, desk: ModelDesk) -> None:
    assert (await brain.get("/model")).json() == {"model": None, "ready": False}
    await _pick(desk, FINDER)
    assert (await brain.get("/model")).json() == {"model": FINDER, "ready": True}

    with capture_logs() as logs:
        answer = await brain.post("/v1/embeddings", json={"model": FINDER, "input": ["Keeps bees", "Bo"]})

    assert [each["embedding"] for each in answer.json()["data"]] == [[10, 1, 0], [2, 1, 0]]
    (asked,) = desk.outside.embedded
    assert (asked["model"], asked["provider"]) == (FINDER, {"zdr": True, "data_collection": "deny"})
    (entry,) = await desk.entries()
    assert (entry.model, entry.role, entry.cost) == (FINDER, "embeddings", Decimal("0.0000002"))
    assert KEY not in answer.text
    assert "bees" not in repr(logs)


async def test_at_the_limit_or_for_another_model_nothing_is_called(brain: AsyncClient, desk: ModelDesk) -> None:
    await _pick(desk, FINDER)
    changed = await brain.post("/v1/embeddings", json={"model": SEEKER, "input": "Bo"})
    assert (changed.status_code, changed.json()["error"]) == (409, "embedding_model_changed")

    await desk.limit("0")
    refused = await brain.post("/v1/embeddings", json={"model": FINDER, "input": "Bo"})
    assert refused.status_code >= 400
    assert (await brain.get("/model")).json() == {"model": FINDER, "ready": False}
    assert (desk.outside.embedded, await desk.entries()) == ([], [])


async def test_only_the_brain_may_ask_and_only_that(brain: AsyncClient) -> None:
    for token in ("", "Bearer another"):
        assert (await brain.get("/model", headers={"authorization": token})).status_code == 401
    for path in ("/api/items", "/v1/chat/completions", "/docs", "/openapi.json"):
        assert (await brain.get(path)).status_code == 404
