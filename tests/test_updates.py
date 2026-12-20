"""Updates that ask first (tech §1.10): the updater's offers, the card's answer, and the results, through both APIs."""

import uuid
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from httpx2 import ASGITransport, AsyncClient

from jess.api.admin import create_admin_app
from jess.commands import Actor, execute
from jess.commands.decisions.expiry import ExpireDecision
from jess.commands.updates import offers
from jess.db.database import Database
from jess.settings import AdminSettings, JessSettings
from tests.conftest import write_headers

TOKEN = "updater token, not a real one"  # noqa: S105
REPOSITORY = "ghcr.io/kahncode/jess"


def image(digit: str) -> str:
    return f"{REPOSITORY}@sha256:{digit * 64}"


def offer(version: str, of: str = "1") -> dict[str, Any]:
    return {"version": version, "image": image(of), "running_version": "0.1.0", "notes": "Features\n- Faster weeks"}


@pytest.fixture
async def admin(settings: JessSettings, database: Database, tmp_path: Path) -> AsyncIterator[AsyncClient]:
    token_file = tmp_path / "secrets ü" / "updater_token"
    token_file.parent.mkdir()
    token_file.write_text(TOKEN, encoding="utf-8")
    app = create_admin_app(settings.model_copy(update={"admin": AdminSettings(token_file=token_file)}), database)
    headers = {"Authorization": f"Bearer {TOKEN}"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://admin", headers=headers) as client:
        yield client


async def answer_of(admin: AsyncClient, version: str, of: str = "1") -> str | None:
    response = await admin.get(f"/admin/updates/offers/{version}", params={"image": image(of)})
    assert response.status_code == 200, response.text
    return response.json()["answer"]


async def open_cards(api: AsyncClient) -> list[dict[str, Any]]:
    inbox = (await api.get("/api/decisions")).json()
    return [card for group in inbox.values() for card in group if card["kind"] == "updates.install"]


async def answer_card(api: AsyncClient, card: dict[str, Any], *, yes: bool) -> dict[str, Any]:
    body = {"version": card["version"], "answer": {"template": "approve", "approved": yes}}
    response = await api.post(f"/api/decisions/{card['id']}/answer", json=body, headers=write_headers())
    assert response.status_code == 200, response.text
    return response.json()


async def ask_first(api: AsyncClient) -> None:
    changed = await api.patch("/api/settings", json={"update_mode": "ask"}, headers=write_headers())
    assert changed.status_code == 200, changed.text


async def test_a_yes_is_for_that_version_and_image_only_and_undoing_it_stops_the_install(
    api: AsyncClient, admin: AsyncClient
) -> None:
    assert (await admin.get("/admin/updates/mode")).json() == {"mode": "auto"}
    await ask_first(api)
    assert (await admin.get("/admin/updates/mode")).json() == {"mode": "ask"}
    assert (await admin.post("/admin/updates/offers", json=offer("0.2.0"))).status_code == 200
    assert (await admin.post("/admin/updates/offers", json=offer("0.2.0"))).status_code == 200
    [card] = await open_cards(api)
    assert card["payload"]["yes_label"] == "Install it tonight"
    assert await answer_of(admin, "0.2.0") is None

    answered = await answer_card(api, card, yes=True)

    assert await answer_of(admin, "0.2.0") == "install"
    activity = (await api.get("/api/activity")).json()["entries"]
    [yes] = [entry for entry in activity if entry["summary"] == answered["summary"]]
    assert (await api.post(f"/api/activity/{yes['id']}/undo", headers=write_headers())).status_code == 200
    assert await answer_of(admin, "0.2.0") is None
    [card] = await open_cards(api)
    await answer_card(api, card, yes=True)
    # The same tag, now another image: the yes doesn't cover it, and it is asked about again
    await admin.post("/admin/updates/offers", json=offer("0.2.0", of="2"))
    assert await answer_of(admin, "0.2.0", of="2") is None
    assert await answer_of(admin, "0.2.0") == "install"
    assert len(await open_cards(api)) == 1


async def test_a_newer_version_takes_the_open_cards_place_and_a_skip_is_kept(
    api: AsyncClient, admin: AsyncClient
) -> None:
    await ask_first(api)
    await admin.post("/admin/updates/offers", json=offer("0.2.0"))
    [old] = await open_cards(api)
    await admin.post("/admin/updates/offers", json=offer("0.3.0", of="3"))

    [card] = await open_cards(api)

    assert card["id"] == old["id"]
    assert card["version"] > old["version"]
    body = {"version": old["version"], "answer": {"template": "approve", "approved": True}}
    refused = await api.post(f"/api/decisions/{old['id']}/answer", json=body, headers=write_headers())
    assert refused.json()["error"] == "stale_decision"
    await answer_card(api, card, yes=False)
    assert await answer_of(admin, "0.3.0", of="3") == "skip"
    assert await answer_of(admin, "0.2.0") is None
    history = (await api.get("/api/updates")).json()["history"]
    assert [(entry["version"], entry["outcome"]) for entry in history] == [("0.3.0", "skipped")]


async def test_each_result_is_recorded_once_in_activity_and_the_history(api: AsyncClient, admin: AsyncClient) -> None:
    results = [
        {"outcome": "rolled_back", "version": "0.2.0", "reason": "0.2.0 is unhealthy: not ready"},
        {"outcome": "updated", "version": "0.3.0"},
    ]
    for at, result in enumerate(results):
        body = {
            "id": str(uuid.uuid7()),
            "from_version": "0.1.0",
            "notes": "Fixes\n- A moved routine showed twice",
            "happened_at": f"2026-12-1{at}T03:02:00Z",
            **result,
        }
        assert (await admin.post("/admin/updates/results", json=body)).json() == {"recorded": True}
        assert (await admin.post("/admin/updates/results", json=body)).json() == {"recorded": False}

    history = (await api.get("/api/updates")).json()["history"]
    assert [(entry["version"], entry["outcome"]) for entry in history] == [
        ("0.3.0", "updated"),
        ("0.2.0", "rolled_back"),
    ]
    entries = (await api.get("/api/activity")).json()["entries"]
    lines = [(entry["summary"], entry["failure"]) for entry in entries if entry["actor"] == "system"]
    assert lines == [
        ("Updated to 0.3.0, from 0.1.0", None),
        ("0.2.0 didn't start properly, so I went back to 0.1.0", "0.2.0 is unhealthy: not ready"),
    ]


async def test_before_the_user_exists_the_mode_is_automatic_and_nothing_is_offered(admin: AsyncClient) -> None:
    assert (await admin.get("/admin/updates/mode")).json() == {"mode": "auto"}
    assert (await admin.post("/admin/updates/offers", json=offer("0.2.0"))).status_code == 409


async def test_an_answer_to_a_version_never_offered_is_not_found(api: AsyncClient, admin: AsyncClient) -> None:
    await ask_first(api)
    response = await admin.get("/admin/updates/offers/0.9.0", params={"image": image("9")})
    assert response.status_code == 404


async def test_a_card_that_expires_answers_nothing_so_the_version_waits(
    api: AsyncClient, admin: AsyncClient, database: Database, user_id: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    await ask_first(api)
    monkeypatch.setattr(offers, "CARD_KEPT", timedelta(minutes=-1))
    offered = (await admin.post("/admin/updates/offers", json=offer("0.2.0"))).json()

    async with database.transaction(user_id=user_id) as session:
        await execute(session, ExpireDecision(decision_id=uuid.UUID(offered["decision_id"])), actor=Actor.SYSTEM)

    assert await open_cards(api) == []
    assert await answer_of(admin, "0.2.0") is None
