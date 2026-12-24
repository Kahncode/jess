"""The monthly restore test's results (tech §2.8): recorded once, shown in Settings, and a card when one failed."""

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import pytest
from httpx2 import ASGITransport, AsyncClient

from jess.api.admin import create_admin_app
from jess.db.database import Database
from jess.settings import AdminSettings, JessSettings

TOKEN = "updater token, not a real one"  # noqa: S105


@pytest.fixture
async def admin(
    settings: JessSettings,
    database: Database,
    user_id: UUID,  # noqa: ARG001 - the instance's user, whom the results are for
    tmp_path: Path,
) -> AsyncIterator[AsyncClient]:
    token_file = tmp_path / "updater token é"
    token_file.write_text(TOKEN, encoding="utf-8")
    app = create_admin_app(settings.model_copy(update={"admin": AdminSettings(token_file=token_file)}), database)
    headers = {"Authorization": f"Bearer {TOKEN}"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://admin", headers=headers) as client:
        yield client


def result(day: int, reason: str | None = None) -> dict[str, Any]:
    outcome = "failed" if reason else "passed"
    return {"id": str(uuid7()), "outcome": outcome, "reason": reason, "happened_at": f"2026-12-{day:02}T05:00:00Z"}


async def report(admin: AsyncClient, body: dict[str, Any]) -> bool:
    told = await admin.post("/admin/restore-tests/results", json=body)
    assert told.status_code == 200, told.text
    return told.json()["recorded"]


async def today(api: AsyncClient) -> list[dict[str, Any]]:
    cards = (await api.get("/api/decisions")).json()["today"]
    return [card for card in cards if card["kind"] == "backups.restore_test"]


async def last_test(api: AsyncClient) -> dict[str, str] | None:
    return (await api.get("/api/backups")).json()["last_test"]


async def test_a_failed_test_raises_one_card_which_a_test_that_passes_closes(
    api: AsyncClient, admin: AsyncClient
) -> None:
    assert await last_test(api) is None
    failed = result(1, "a change is missing: <b>items</b>")

    assert [await report(admin, failed) for _ in range(2)] == [True, False]

    [card] = await today(api)
    # Why it failed is technical: beside the card, behind Show work
    assert failed["reason"] not in card["payload"]["line"]
    assert (card["beside"]["work"], card["beside"]["tries"]) == (failed["reason"], 1)
    assert await last_test(api) == {"outcome": "failed", "at": "2026-12-01T05:00:00Z"}
    entries = (await api.get("/api/activity")).json()["entries"]
    assert [entry["failure"] for entry in entries if entry["failure"]] == [failed["reason"]]

    assert await report(admin, result(2))
    assert await today(api) == []
    assert (await last_test(api) or {})["outcome"] == "passed"
    # One that Jess missed, and hears of late, says nothing of now
    assert await report(admin, result(1, "of before"))
    assert await today(api) == []
