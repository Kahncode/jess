"""
Confirming that Jess goes back to a time (tech §2.8, D175): Jess's API, the real `secrets` service, and an authenticator.

What counts is the approval, the file only `secrets` can write and only the host updater reads.
"""

import json
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid7

import pytest
from httpx2 import ASGITransport, AsyncClient, Response

from jess.access import passkeys
from jess.access.setup_codes import create_setup_code
from jess.api.admin import create_admin_app
from jess.api.main import create_app
from jess.db.database import Database
from jess.settings import JessSettings
from jess_secrets.crypto import new_key
from jess_secrets.vault import Vault
from shared.approval_contract import APPROVED_FILE
from tests.authenticator import Authenticator
from tests.conftest import ADDRESS, write_headers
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

    async def add_passkey(self, device: Authenticator) -> str:
        """In Settings, Devices: the first passkey confirms it."""
        asked = (await self._post("/api/passkeys/confirm/options")).json()["value"]
        answer = {"challenge_id": asked["challenge_id"], "credential": self.device.get(asked["options"], ADDRESS)}
        started = (await self._post("/api/passkeys/options", answer)).json()["value"]
        credential = device.create(started["options"], ADDRESS)
        added = await self._post("/api/passkeys", {"challenge_id": started["challenge_id"], "credential": credential})
        assert added.status_code == 200, added.text
        return added.json()["value"]

    async def ask(self, **change: str) -> Response:
        return await self._post(PATH, change or {"action": "go_back", "at": THEN})

    async def answer(
        self, question: dict[str, Any], origin: str = ADDRESS, device: Authenticator | None = None
    ) -> Response:
        credential = (device or self.device).get(question["options"], origin)
        return await self._post(f"{PATH}/{question['id']}", {"credential": credential})

    async def report(self, **result: str) -> None:
        told = await self.admin.post("/admin/going-back/results", json=result)
        assert told.status_code == 200, told.text

    async def going_back(self) -> dict[str, Any]:
        return (await self.api.get("/api/backups")).json()["going_back"]

    async def _post(self, path: str, body: dict[str, Any] | None = None) -> Response:
        return await self.api.post(path, headers=write_headers(), json=body)


@pytest.fixture
async def jess(settings: JessSettings, database: Database, tmp_path: Path) -> AsyncIterator[Jess]:
    """Signed in with the first passkey, as the installer's setup code makes it: the server says nothing else of it."""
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
    async with database.transaction() as session:
        code = await create_setup_code(session)
    app = create_app(settings)
    await app.state.secrets.close()
    vault = Vault.open(folder / "vault.db", new_key())
    app.state.secrets = client_of(service(vault), folder)
    admin = ASGITransport(create_admin_app(settings, database))
    async with (
        AsyncClient(transport=ASGITransport(app), base_url=ADDRESS) as api,
        AsyncClient(transport=admin, base_url="http://admin", headers={"Authorization": f"Bearer {UPDATER}"}) as told,
    ):
        jess = Jess(api, told, vault)
        started = (await api.post("/api/setup/options", headers=write_headers())).json()
        credential = jess.device.create(started["options"], ADDRESS)
        body = {"challenge_id": started["challenge_id"], "setup_code": code, "credential": credential}
        assert (await api.post("/api/setup", json=body, headers=write_headers())).status_code == 200
        yield jess
    await app.state.secrets.close()
    await app.state.database.close()


async def test_the_passkey_you_sign_in_with_confirms_one_change_once(jess: Jess) -> None:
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


async def test_a_passkey_added_in_settings_confirms_until_it_is_removed(jess: Jess) -> None:
    added = Authenticator()
    passkey = await jess.add_passkey(added)
    assert (await jess.answer((await jess.ask()).json()["value"], device=added)).status_code == 202
    jess.vault.path.with_name(APPROVED_FILE).unlink()

    question = (await jess.ask()).json()["value"]
    removed = await jess.api.delete(f"/api/passkeys/{passkey}", headers=write_headers())
    assert removed.status_code == 200
    assert (await jess.answer(question, device=added)).status_code == 403
    assert jess.approved is None


async def test_a_question_takes_one_answer_even_a_wrong_one(jess: Jess) -> None:
    question = (await jess.ask()).json()["value"]
    assert (await jess.answer(question, "https://jess.example")).status_code == 403
    assert (await jess.answer(question)).status_code == 403
    assert jess.approved is None


async def test_an_open_session_alone_confirms_nothing(jess: Jess) -> None:
    question = (await jess.ask()).json()["value"]
    stranger = Authenticator()
    stranger.create({"rp": {"id": "jess.test"}, "user": {"id": "amVzcw"}, "challenge": "AQID"}, ADDRESS)

    refused = await jess.answer(question, device=stranger)

    assert (refused.status_code, refused.json()["error"]) == (403, "passkey_refused")
    assert jess.approved is None


async def _another_site(jess: Jess, _patch: pytest.MonkeyPatch) -> Response:
    return await jess.answer((await jess.ask()).json()["value"], "https://jess.example")


async def _too_late(jess: Jess, patch: pytest.MonkeyPatch) -> Response:
    patch.setattr(passkeys, "CEREMONY_TIMEOUT", timedelta(0))
    return await jess.answer((await jess.ask()).json()["value"])


async def _another_question(jess: Jess, _patch: pytest.MonkeyPatch) -> Response:
    first, second = [(await jess.ask()).json()["value"] for _ in range(2)]
    return await jess.answer({"id": second["id"], "options": first["options"]})


async def _signing_in(jess: Jess, _patch: pytest.MonkeyPatch) -> Response:
    asked = (await jess.api.post("/api/sign-in/options", headers=write_headers(), json={})).json()
    return await jess.answer({"id": asked["challenge_id"], "options": asked["options"]})


@pytest.mark.parametrize("answered", [_another_site, _too_late, _another_question, _signing_in])
async def test_an_answer_that_is_not_fresh_and_for_this_change_is_refused(
    jess: Jess, monkeypatch: pytest.MonkeyPatch, answered: Callable[[Jess, pytest.MonkeyPatch], Awaitable[Response]]
) -> None:
    assert (await answered(jess, monkeypatch)).status_code == 403
    assert jess.approved is None


async def test_only_a_moment_with_a_backup_can_be_asked_for(jess: Jess) -> None:
    tomorrow = (datetime.now(UTC) + timedelta(days=1)).isoformat()

    for at in ("2026-12-20T02:00:00Z", tomorrow):
        assert (await jess.ask(action="go_back", at=at)).json()["error"] == "no_such_moment"
    assert datetime.fromisoformat((await jess.going_back())["earliest"]) == FULL_AT


async def test_what_it_did_is_told_once_and_can_be_undone_while_the_database_left_stays(jess: Jess) -> None:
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
