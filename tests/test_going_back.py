"""
Confirming that Jess goes back to a time (tech §2.8, D75): Jess's API, the real `secrets` service, and an authenticator.

What counts is the approval, the file only `secrets` can write and only the host updater reads.
"""

import json
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import pytest
from httpx2 import ASGITransport, AsyncClient, Response

from jess.api.admin import create_admin_app
from jess.api.main import create_app
from jess.api.sessions import SESSION_COOKIE
from jess.db.database import Database
from jess.settings import JessSettings
from jess_secrets import approvals, passkeys
from jess_secrets.crypto import new_key
from jess_secrets.vault import Vault
from shared.approval_contract import APPROVED_FILE
from tests.authenticator import Authenticator
from tests.conftest import ADDRESS, signed_in_token, write_headers
from tests.secrets_service import client_of, service

FULL_AT = datetime(2026, 12, 20, 2, 5, tzinfo=UTC)
THEN = "2026-12-21T17:00:00Z"
PATH = "/api/backups/going-back"
UPDATER = "the-updater-token"


@dataclass
class Jess:
    api: AsyncClient
    admin: AsyncClient
    vault: Vault
    device: Authenticator = field(default_factory=Authenticator)

    @property
    def approved(self) -> dict[str, Any] | None:
        path = self.vault.path.with_name(APPROVED_FILE)
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None

    def server_asks_for_a_passkey(self) -> None:
        """As `jess setup-code` does on the server, as root."""
        passkeys.expect(self.vault.path, datetime.now(UTC))

    async def add_passkey(self) -> str:
        started = (await self._post("/api/passkeys/options")).json()["value"]
        credential = self.device.create(started["options"], ADDRESS)
        added = await self._post("/api/passkeys", {"challenge_id": started["challenge_id"], "credential": credential})
        assert added.status_code == 200, added.text
        return added.json()["value"]

    async def ask(self, **change: str) -> Response:
        return await self._post(PATH, change or {"action": "go_back", "at": THEN})

    async def answer(self, question: dict[str, Any], origin: str = ADDRESS) -> Response:
        credential = self.device.get(question["options"], origin)
        return await self._post(f"{PATH}/{question['id']}", {"credential": credential})

    async def report(self, **result: str) -> None:
        told = await self.admin.post("/admin/going-back/results", json=result)
        assert told.status_code == 200, told.text

    async def going_back(self) -> dict[str, Any]:
        return (await self.api.get("/api/backups")).json()["going_back"]

    async def _post(self, path: str, body: dict[str, Any] | None = None) -> Response:
        return await self.api.post(path, headers=write_headers(), json=body)


@pytest.fixture
async def jess(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[Jess]:
    folder = tmp_path / "srv é"
    full = folder / "db" / "basebackups_005" / "base_000000010000000000000002_backup_stop_sentinel.json"
    full.parent.mkdir(parents=True)
    full.write_text(json.dumps({"FinishTime": FULL_AT.isoformat()}), encoding="utf-8")
    token_file = folder / "updater_token"
    token_file.write_text(UPDATER, encoding="utf-8")
    settings = settings.model_copy(
        update={
            "backups": settings.backups.model_copy(update={"database": folder / "db"}),
            "admin": settings.admin.model_copy(update={"token_file": token_file}),
        }
    )
    async with database.transaction(user_id=user_id) as session:
        token = await signed_in_token(session)
    app = create_app(settings)
    await app.state.secrets.close()
    vault = Vault.open(folder / "vault.db", new_key())
    app.state.secrets = client_of(service(vault), folder)
    admin = ASGITransport(create_admin_app(settings, database))
    async with (
        AsyncClient(transport=ASGITransport(app), base_url=ADDRESS, cookies={SESSION_COOKIE: token}) as api,
        AsyncClient(transport=admin, base_url="http://admin", headers={"Authorization": f"Bearer {UPDATER}"}) as told,
    ):
        yield Jess(api, told, vault)
    await app.state.secrets.close()
    await app.state.database.close()


async def test_a_passkey_the_server_asked_for_confirms_one_change_once(jess: Jess) -> None:
    jess.server_asks_for_a_passkey()
    await jess.add_passkey()
    question = (await jess.ask()).json()["value"]
    assert jess.approved is None

    assert (await jess.answer(question)).status_code == 202

    approved = jess.approved
    assert approved is not None
    assert approved["change"] == {"action": "go_back", "at": THEN, "undoes": None}
    assert approved["id"] == question["id"]
    jess.vault.path.with_name(APPROVED_FILE).unlink()
    assert (await jess.answer(question)).status_code == 403
    assert jess.approved is None


async def test_a_passkey_jess_made_by_itself_confirms_nothing(jess: Jess) -> None:
    """A compromised `jess` can report a passkey of its own, but not have the server ask for it."""
    await jess.add_passkey()
    refused = await jess.ask()
    assert (refused.status_code, refused.json()["error"]) == (409, "no_confirming_passkey")

    # One window takes one passkey: nothing slips in behind yours
    jess.server_asks_for_a_passkey()
    await jess.add_passkey()
    asked_for = set(jess.device.passkeys)
    jess.device = Authenticator()
    await jess.add_passkey()
    allowed = (await jess.ask()).json()["value"]["options"]["allowCredentials"]
    assert len(allowed) == 1
    assert not set(jess.device.passkeys) & asked_for
    question = (await jess.ask()).json()["value"]
    assert (await jess.answer(question)).status_code == 403
    assert jess.approved is None


async def _another_site(jess: Jess, _patch: pytest.MonkeyPatch) -> Response:
    return await jess.answer((await jess.ask()).json()["value"], "https://jess.example")


async def _too_late(jess: Jess, patch: pytest.MonkeyPatch) -> Response:
    patch.setattr(approvals, "VALID_FOR", timedelta(0))
    return await jess.answer((await jess.ask()).json()["value"])


async def _another_question(jess: Jess, _patch: pytest.MonkeyPatch) -> Response:
    first, second = [(await jess.ask()).json()["value"] for _ in range(2)]
    return await jess.answer({"id": second["id"], "options": first["options"]})


@pytest.mark.parametrize("answered", [_another_site, _too_late, _another_question])
async def test_an_answer_that_is_not_fresh_and_for_this_change_is_refused(
    jess: Jess, monkeypatch: pytest.MonkeyPatch, answered: Callable[[Jess, pytest.MonkeyPatch], Awaitable[Response]]
) -> None:
    jess.server_asks_for_a_passkey()
    await jess.add_passkey()

    assert (await answered(jess, monkeypatch)).status_code == 403
    assert jess.approved is None


async def test_a_passkey_removed_in_jess_confirms_nothing_any_more(jess: Jess) -> None:
    jess.server_asks_for_a_passkey()
    passkey = await jess.add_passkey()
    removed = await jess.api.delete(f"/api/passkeys/{passkey}", headers=write_headers())
    assert removed.status_code == 200

    assert (await jess.ask()).json()["error"] == "no_confirming_passkey"


async def test_only_a_moment_with_a_backup_can_be_asked_for(jess: Jess) -> None:
    jess.server_asks_for_a_passkey()
    await jess.add_passkey()
    tomorrow = (datetime.now(UTC) + timedelta(days=1)).isoformat()

    for at in ("2026-12-20T02:00:00Z", tomorrow):
        assert (await jess.ask(action="go_back", at=at)).json()["error"] == "no_such_moment"
    assert datetime.fromisoformat((await jess.going_back())["earliest"]) == FULL_AT


async def test_what_it_did_is_told_once_and_can_be_undone_while_the_database_left_stays(jess: Jess) -> None:
    jess.server_asks_for_a_passkey()
    await jess.add_passkey()
    now = datetime.now(UTC)
    done = {"id": str(uuid7()), "action": "go_back", "outcome": "done", "at": THEN, "happened_at": now.isoformat()}
    kept = (now + timedelta(days=7)).isoformat()
    for _ in range(2):
        await jess.report(**done, undo_until=kept)

    view = await jess.going_back()
    assert (view["last"]["outcome"], view["undo"]["id"]) == ("done", done["id"])
    entries = (await jess.api.get("/api/activity")).json()["entries"]
    assert [entry["summary"] for entry in entries].count("Went back to Mon 21/12 17:00") == 1
    question = (await jess.ask(action="undo", undoes=done["id"])).json()["value"]
    assert (await jess.answer(question)).status_code == 202
    assert jess.approved is not None
    assert jess.approved["change"]["undoes"] == done["id"]

    gone = {**done, "id": str(uuid7()), "happened_at": (now + timedelta(seconds=1)).isoformat()}
    await jess.report(**gone, undo_until=(now - timedelta(seconds=1)).isoformat())
    assert (await jess.going_back())["undo"] is None
    assert (await jess.ask(action="undo", undoes=gone["id"])).json()["error"] == "nothing_to_undo"
