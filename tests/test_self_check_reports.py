"""The security self-check's failures (tech §1.18): one card for as long as they last, however often reported."""

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from httpx2 import ASGITransport, AsyncClient

from jess.api.admin import create_admin_app
from jess.db.database import Database
from jess.settings import AdminSettings, JessSettings
from tests.conftest import write_headers

TOKEN = "updater token, not a real one"  # noqa: S105


@pytest.fixture
async def admin(
    settings: JessSettings,
    database: Database,
    user_id: UUID,  # noqa: ARG001 - the instance's user, whom the reports are for
    tmp_path: Path,
) -> AsyncIterator[AsyncClient]:
    token_file = tmp_path / "updater token é"
    token_file.write_text(TOKEN, encoding="utf-8")
    app = create_admin_app(settings.model_copy(update={"admin": AdminSettings(token_file=token_file)}), database)
    headers = {"Authorization": f"Bearer {TOKEN}"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://admin", headers=headers) as client:
        yield client


async def report(admin: AsyncClient, *failing: str, unmade: tuple[str, ...] = (), day: int = 1) -> bool:
    failures = [{"id": each, "message": f"{each} is open to <all>", "made": True} for each in failing]
    failures += [{"id": each, "message": f"Could not check: {each}", "made": False} for each in unmade]
    body = {"failures": failures, "happened_at": f"2026-12-{day:02}T03:00:00Z"}
    told = await admin.post("/admin/self-check/results", json=body)
    assert told.status_code == 200, told.text
    return told.json()["recorded"]


async def today(api: AsyncClient) -> list[dict[str, Any]]:
    cards = (await api.get("/api/decisions")).json()["today"]
    return [card for card in cards if card["kind"] == "updates.self_check"]


async def failures(api: AsyncClient) -> list[str]:
    entries = (await api.get("/api/activity")).json()["entries"]
    return [entry["failure"] for entry in entries if entry["failure"]]


async def close(api: AsyncClient, card: dict[str, Any], option: str) -> None:
    body = {"version": card["version"], "answer": {"template": "choose", "option": option}}
    answered = await api.post(f"/api/decisions/{card['id']}/answer", json=body, headers=write_headers())
    assert answered.status_code == 200, answered.text


async def test_a_failure_found_ten_nights_is_one_card_until_a_check_passes(
    api: AsyncClient, admin: AsyncClient
) -> None:
    assert not await report(admin)

    assert [await report(admin, "listeners", day=day) for day in range(1, 11)] == [True] + [False] * 9

    [card] = await today(api)
    assert "listeners is open to &lt;all>" in card["payload"]["line"]
    assert await failures(api) == ["listeners: listeners is open to <all>"]

    # Another check fails too: the same card says so
    assert await report(admin, "vault-key", "listeners")
    assert not await report(admin, "listeners", "vault-key")
    [changed] = await today(api)
    assert (changed["id"], changed["version"]) == (card["id"], card["version"] + 1)
    assert len(await failures(api)) == 2

    assert [await report(admin) for _ in range(2)] == [True, False]
    assert await today(api) == []
    assert await report(admin, "listeners", "vault-key")
    [new] = await today(api)
    assert new["id"] != card["id"]


async def test_a_card_you_closed_stays_closed_until_the_check_passed_and_fails_again(
    api: AsyncClient, admin: AsyncClient
) -> None:
    await report(admin, "listeners")
    [card] = await today(api)
    await close(api, card, "leave")

    assert not await report(admin, "listeners")
    assert await today(api) == []

    assert await report(admin)
    assert await report(admin, "listeners")
    assert len(await today(api)) == 1


async def test_a_check_that_couldnt_be_made_says_so_and_asks_again_once_it_really_fails(
    api: AsyncClient, admin: AsyncClient
) -> None:
    await report(admin, unmade=("listeners",))
    [card] = await today(api)
    assert "couldn't be made" in card["payload"]["title"]
    assert "less protected" not in card["payload"]["line"]
    await close(api, card, "leave")
    assert not await report(admin, unmade=("listeners",))

    assert await report(admin, "listeners", unmade=("sandbox",))
    [failing] = await today(api)
    assert failing["payload"]["title"] == "A safety check of your server failed"
    assert "less protected" in failing["payload"]["line"]
    assert "Could not check: sandbox" in failing["payload"]["line"]


async def test_one_you_said_you_fixed_comes_back_if_it_still_fails(api: AsyncClient, admin: AsyncClient) -> None:
    await report(admin, "listeners")
    [card] = await today(api)
    await close(api, card, "fixed")

    assert [await report(admin, "listeners") for _ in range(2)] == [True, False]
    assert len(await today(api)) == 1
