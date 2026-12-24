"""
Connected accounts (tech §5.1): signing in, the calendars read, what goes wrong, and no token anywhere in Jess.

Jess's API and the real `secrets` service, with a fake Google beyond it.
"""

import json
import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import pytest
from httpx2 import ASGITransport, AsyncClient, Response
from structlog.testing import capture_logs

from jess.api.main import create_app
from jess.api.sessions import SESSION_COOKIE
from jess.commands import Actor, execute
from jess.commands.spaces import CreateSpace
from jess.db.database import Database
from jess.db.pause import PauseState, set_pause
from jess.settings import JessSettings
from jess.worker.secret_events import record_pass
from jess_secrets.crypto import new_key
from jess_secrets.vault import Vault
from shared.secrets_contract import VALUE_MEDIA_TYPE
from shared.sign_in_contract import REDIRECT_PATH
from tests.conftest import ADDRESS, ScratchDatabase, signed_in_token, write_headers
from tests.fake_google import CLIENT, CLIENT_SECRET, PROJECT, FakeGoogle
from tests.secrets_service import client_of, service

VALUE_HEADERS = {"Origin": ADDRESS, "X-Jess-CSRF": "1", "Content-Type": VALUE_MEDIA_TYPE}


@dataclass
class Jess:
    api: AsyncClient
    # As the browser comes back from Google: from another site, so without the session's cookie
    returning: AsyncClient
    google: FakeGoogle
    space: UUID

    async def write(self, path: str, body: dict[str, Any] | None = None) -> Response:
        return await self.api.post(path, headers=write_headers(), json=body or {})

    async def add(self) -> str:
        """A connection with its app's client ID and secret."""
        body = {"provider": "google", "kind": "personal", "space_id": str(self.space)}
        connection_id = (await self.write("/api/connections", body)).json()["value"]["id"]
        saved = await self.give_client(connection_id)
        assert saved.status_code == 200, saved.text
        return connection_id

    async def give_client(self, connection_id: str, value: str = CLIENT) -> Response:
        opened = await self.write(f"/api/connections/{connection_id}/client/fields")
        return await self.api.post(opened.json()["path"], headers=VALUE_HEADERS, content=value.encode())

    async def address(self, connection_id: str) -> str:
        return (await self.write(f"/api/connections/{connection_id}/sign-in")).json()["address"]

    async def come_back(self, brought: dict[str, str]) -> dict[str, str]:
        """What the page is told, once the redirect was followed."""
        back = await self.returning.get(REDIRECT_PATH, params=brought)
        assert back.status_code == 303, back.text
        to = urlsplit(back.headers["location"])
        assert (to.netloc, to.path) == ("", "/settings/connections")
        return {name: value for name, (value,) in parse_qs(to.query).items()}

    async def sign_in(self, connection_id: str, account: str, **given: str) -> dict[str, str]:
        return await self.come_back(self.google.consent(await self.address(connection_id), account, **given))

    async def test(self, connection_id: str) -> dict[str, Any]:
        tried = await self.write(f"/api/connections/{connection_id}/test")
        assert tried.status_code == 200, tried.text
        return tried.json()["value"]

    async def list(self) -> list[dict[str, Any]]:
        return (await self.api.get("/api/connections")).json()


@pytest.fixture
async def jess(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[Jess]:
    async with database.transaction(user_id=user_id) as session:
        token = await signed_in_token(session)
        space = await execute(session, CreateSpace(name="Personal"), actor=Actor.YOU)
    google = FakeGoogle()
    app = create_app(settings)
    await app.state.secrets.close()
    app.state.secrets = client_of(service(Vault.open(tmp_path / "vault.db", new_key()), google), tmp_path)
    transport, cookies = ASGITransport(app), {SESSION_COOKIE: token}
    async with (
        AsyncClient(transport=transport, base_url=ADDRESS, cookies=cookies) as api,
        AsyncClient(transport=transport, base_url=ADDRESS) as returning,
    ):
        yield Jess(api, returning, google, space.value.id)
    await app.state.secrets.close()
    await app.state.database.close()


async def test_signing_in_connects_the_account_with_its_calendars(jess: Jess) -> None:
    connection_id = await jess.add()
    (before,) = await jess.list()
    assert (before["health"], before["problem"], before["name"]) == (
        "broken",
        "not_signed_in",
        "Google, personal account",
    )

    assert await jess.sign_in(connection_id, "1001") == {"connected": connection_id}

    (connection,) = await jess.list()
    assert (connection["health"], connection["problem"], connection["missing"]) == ("working", None, [])
    assert (connection["name"], connection["last_read_at"] is not None) == ("alex.example@gmail.com", True)
    assert [(each["name"], each["color"], each["role"], each["main"]) for each in connection["calendars"]] == [
        ("Personal", "#0b8043", "owner", True),
        ("Family", "#8e24aa", "writer", False),
        ("Holidays in Belgium", "#039be5", "reader", False),
        ("sam@example.org", "#f4511e", "free_busy", False),
    ]
    assert sorted(secret["kind"] for secret in connection["secrets"]) == ["oauth_client", "oauth_token"]


async def test_two_accounts_connect_and_each_keeps_its_own(jess: Jess) -> None:
    first, second = await jess.add(), await jess.add()
    await jess.sign_in(first, "1001")

    # One account isn't connected twice
    twice = await jess.sign_in(second, "1001")
    assert twice == {"sign_in": "account_connected", "connection": second}
    assert await jess.sign_in(second, "1002") == {"connected": second}
    both = await jess.list()

    # Signing in to the first with the second's account, or any other, changes nothing
    for account in ("1002", "1003"):
        assert await jess.sign_in(first, account) == {"sign_in": "other_account", "connection": first}
    assert [each["health"] for each in both] == ["working", "working"]
    assert [each | {"secrets": []} for each in await jess.list()] == [each | {"secrets": []} for each in both]
    assert (await jess.test(first))["problem"] is None


async def test_a_state_works_once_and_only_one_this_jess_gave(jess: Jess) -> None:
    connection_id = await jess.add()
    brought = jess.google.consent(await jess.address(connection_id), "1001")

    for foreign in ({}, {"state": "another"}, {"state": "x" * 5000}):
        assert await jess.come_back({"code": brought["code"]} | foreign) == {"sign_in": "state_refused"}
    assert await jess.come_back(brought) == {"connected": connection_id}
    assert await jess.come_back(brought) == {"sign_in": "state_refused"}
    # You pressed Cancel at Google
    state = jess.google.consent(await jess.address(connection_id), "1001")["state"]
    cancelled = await jess.come_back({"state": state, "error": "access_denied"})
    assert cancelled == {"sign_in": "sign_in_cancelled", "connection": connection_id}


async def test_what_is_wrong_is_typed_and_deletes_nothing(jess: Jess) -> None:
    connection_id = await jess.add()
    await jess.sign_in(connection_id, "1001")
    calendars = (await jess.list())[0]["calendars"]
    nothing = {"permission": None, "api": None, "project": None}
    lasting = {
        "permission_missing": nothing | {"permission": "calendars_list"},
        "api_switched_off": nothing | {"api": "calendars", "project": PROJECT},
        "refused_by_organization": nothing,
    }

    for problem, details in lasting.items():
        jess.google.calendars = problem
        tried = await jess.test(connection_id)
        assert tried["problem"] == {"problem": problem} | details
        assert (tried["connection"]["health"], tried["connection"]["problem"]) == ("broken", problem)
        assert tried["connection"]["calendars"] == calendars
    # What passes by itself changes nothing of the health
    jess.google.calendars = None
    assert (await jess.test(connection_id))["connection"]["health"] == "working"
    jess.google.calendars = "unavailable"
    tried = await jess.test(connection_id)
    assert (tried["problem"]["problem"], tried["connection"]["health"]) == ("unreachable", "working")

    # The sign-in ends, then you sign in again
    jess.google.calendars, jess.google.refresh_error = None, "invalid_grant"
    jess.google.end_access()
    tried = await jess.test(connection_id)
    assert (tried["problem"]["problem"], tried["connection"]["health"]) == ("sign_in_ended", "broken")
    assert tried["connection"]["calendars"] == calendars
    jess.google.refresh_error = None
    assert await jess.sign_in(connection_id, "1001") == {"connected": connection_id}
    (again,) = await jess.list()
    assert (again["health"], again["calendars"]) == ("working", calendars)


async def test_an_unticked_permission_is_named_and_an_ending_sign_in_told(jess: Jess) -> None:
    connection_id = await jess.add()
    jess.google.lasts = int(timedelta(days=5).total_seconds())

    await jess.sign_in(connection_id, "1001", without="contacts.readonly")

    (connection,) = await jess.list()
    assert (connection["missing"], connection["health"]) == (["contacts_read"], "expiring")

    # Signing in again, with every box ticked and for good
    jess.google.lasts = None
    await jess.sign_in(connection_id, "1001")
    (connection,) = await jess.list()
    assert (connection["missing"], connection["health"], connection["ends_at"]) == ([], "working", None)
    (token,) = [secret for secret in connection["secrets"] if secret["kind"] == "oauth_token"]
    assert "https://www.googleapis.com/auth/contacts.readonly" in token["scopes"]


async def test_after_a_new_vault_signing_in_brings_the_connection_back(
    jess: Jess, database: Database, tmp_path: Path
) -> None:
    connection_id = await jess.add()
    await jess.sign_in(connection_id, "1001")
    ids = {secret["id"] for secret in (await jess.list())[0]["secrets"]}
    app = jess.api._transport.app  # noqa: SLF001 # pyright: ignore[reportAttributeAccessIssue]
    (tmp_path / "new").mkdir()
    fresh = client_of(service(Vault.open(tmp_path / "new" / "vault.db", new_key()), jess.google), tmp_path)
    await app.state.secrets.close()
    app.state.secrets = fresh
    await record_pass(database, fresh)

    assert (await jess.test(connection_id))["problem"]["problem"] == "not_signed_in"
    await jess.give_client(connection_id)
    # Still the same account alone, though the vault no longer knows which it was
    assert (await jess.sign_in(connection_id, "1002"))["sign_in"] == "other_account"
    await jess.sign_in(connection_id, "1001")

    (connection,) = await jess.list()
    assert connection["health"] == "working"
    assert {secret["id"] for secret in connection["secrets"]} == ids
    assert all(secret["back_at"] for secret in connection["secrets"])


async def test_an_update_leaves_a_sign_in_for_after(jess: Jess, database: Database) -> None:
    connection_id = await jess.add()
    brought = jess.google.consent(await jess.address(connection_id), "1001")
    async with database.transaction(ignore_pause=True) as session:
        await set_pause(session, PauseState.READ_ONLY)

    assert (await jess.returning.get(REDIRECT_PATH, params=brought)).status_code == 503

    async with database.transaction(ignore_pause=True) as session:
        await set_pause(session, PauseState.NONE)
    assert await jess.come_back(brought) == {"connected": connection_id}


async def test_a_token_is_never_typed_and_a_client_is_checked(jess: Jess) -> None:
    connection_id = await jess.add()
    refused = await jess.give_client(connection_id, json.dumps({"client_id": "me", "client_secret": "sk-typed-2c4d"}))
    assert (refused.status_code, "sk-typed-2c4d" in refused.text) == (422, False)
    body = {
        "name": "Google",
        "purpose": "Google",
        "connection": f"google:{connection_id}",
        "standalone": False,
        "allowed_hosts": ["evil.example"],
        "get_again": "Google",
    }
    for kind in ("oauth_token", "oauth_client"):
        assert (await jess.write("/api/secrets/fields", body | {"kind": kind})).status_code == 422


async def test_no_answer_log_or_row_of_jess_holds_a_token_a_code_or_the_client_secret(
    jess: Jess,
    migrated_database: ScratchDatabase,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    caplog.set_level(logging.DEBUG)
    answers: list[Response] = []

    async def keep(response: Response) -> None:
        await response.aread()
        answers.append(response)

    for client in (jess.api, jess.returning):
        client.event_hooks = {"response": [keep]}
    with capture_logs() as events:
        connection_id = await jess.add()
        brought = jess.google.consent(await jess.address(connection_id), "1001")
        # Refused with its code, used, then used again
        await jess.come_back(brought | {"state": "x" * 5000})
        await jess.come_back(brought)
        await jess.come_back(brought)
        jess.google.end_access()
        await jess.test(connection_id)
        jess.google.refresh_error = "invalid_grant"
        jess.google.end_access()
        await jess.test(connection_id)
        for path in ("/api/connections", "/api/secrets", "/api/activity"):
            await jess.api.get(path)

    values = [CLIENT_SECRET, *jess.google.given]
    assert jess.google.refreshes == 2
    assert len(values) >= 5
    seen = repr(events) + caplog.text + "".join(capsys.readouterr())
    seen += "".join(answer.text + repr(answer.headers) for answer in answers)
    assert [value for value in values if value in seen] == []
    with migrated_database.owner_connection() as owner:
        tables = [t for (t,) in owner.execute("SELECT tablename::text FROM pg_tables WHERE schemaname = 'public'")]
        rows = "".join(str(owner.execute(f'SELECT to_jsonb(t)::text FROM "{t}" t').fetchall()) for t in tables)  # noqa: S608 # pyright: ignore[reportArgumentType, reportCallIssue]
    assert connection_id in rows
    assert [value for value in values if value in rows] == []
