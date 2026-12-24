"""
The secret inventory: each change and use of a secret recorded once, and no value anywhere in Jess (tech §6.1).

Jess's API and the real `secrets` service, talking over ASGI.
"""

import logging
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from httpx2 import ASGITransport, AsyncClient, Response
from sqlalchemy import select, text
from structlog.testing import capture_logs

from jess.api.main import create_app
from jess.api.sessions import SESSION_COOKIE
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.expiring import WARN_BEFORE
from jess.commands.secrets.inventory import list_secrets
from jess.commands.secrets.recording import record_secret_events
from jess.db.database import Database
from jess.db.models import SecretUse
from jess.db.pause import PauseState, set_pause
from jess.settings import JessSettings
from jess.worker.main import run_worker
from jess.worker.secret_events import record_pass
from jess_secrets.crypto import new_key
from jess_secrets.vault import Vault
from shared.secrets_contract import VALUE_MEDIA_TYPE, SecretEvent, Used
from tests.conftest import ADDRESS, ScratchDatabase, signed_in_token, write_headers
from tests.secrets_service import HOST, FakeVault, added, client_of, details, service

RUN = UUID("01900000-0000-7000-8000-0000000000aa")
VALUE_HEADERS = {"Origin": ADDRESS, "X-Jess-CSRF": "1", "Content-Type": VALUE_MEDIA_TYPE}


@dataclass
class Jess:
    api: AsyncClient
    vault: Vault
    secrets: SecretsClient

    async def _opened(self, path: str, body: dict[str, Any]) -> str:
        opened = await self.api.post(path, headers=write_headers(), json=body)
        assert opened.status_code == 200, opened.text
        return opened.json()["path"]

    async def open(self, **given: Any) -> str:  # noqa: ANN401
        return await self._opened("/api/secrets/fields", details(**given).model_dump(mode="json"))

    async def post_value(self, path: str, value: str) -> Response:
        return await self.api.post(path, headers=VALUE_HEADERS, content=value.encode())

    async def add(self, value: str = "sk-1", **given: Any) -> dict[str, Any]:  # noqa: ANN401
        saved = await self.post_value(await self.open(**given), value)
        assert saved.status_code == 200, saved.text
        return saved.json()

    async def replace(self, secret_id: str, value: str = "sk-2") -> dict[str, Any]:
        return (await self.post_value(await self._opened(f"/api/secrets/{secret_id}/fields", {}), value)).json()

    async def list(self) -> list[dict[str, Any]]:
        return (await self.api.get("/api/secrets")).json()

    async def activity(self) -> list[tuple[str, str, str]]:
        entries = (await self.api.get("/api/activity")).json()["entries"]
        return [(entry["actor"], entry["summary"], entry["undo"]) for entry in entries]

    async def cards(self) -> list[dict[str, Any]]:
        inbox = (await self.api.get("/api/decisions")).json()
        return [*inbox["today"], *inbox["this_week"], *inbox["no_rush"]]


@pytest.fixture
async def jess(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[Jess]:
    async with database.transaction(user_id=user_id) as session:
        token = await signed_in_token(session)
    vault = Vault.open(tmp_path / "vault.db", new_key())
    # Its recovery kit is saved: no card asks for it here
    vault.check_code(vault.write_kit("").split()[-1])
    app = create_app(settings)
    await app.state.secrets.close()
    app.state.secrets = client_of(service(vault), tmp_path)
    async with AsyncClient(transport=ASGITransport(app), base_url=ADDRESS, cookies={SESSION_COOKIE: token}) as client:
        yield Jess(client, vault, app.state.secrets)
    await app.state.secrets.close()
    await app.state.database.close()


async def test_adding_replacing_and_deleting_update_the_inventory_and_activity(jess: Jess) -> None:
    added = await jess.add()
    assert await jess.list() == [added]
    assert {name: added[name] for name in ("name", "kind", "connection", "allowed_hosts", "last_used_at")} == {
        "name": "OpenRouter key",
        "kind": "api_key",
        "connection": "openrouter",
        "allowed_hosts": [HOST],
        "last_used_at": None,
    }

    replaced = await jess.replace(added["id"])
    assert replaced["saved_at"] > added["saved_at"]
    assert replaced | {"saved_at": added["saved_at"]} == added
    assert jess.vault.use(UUID(added["id"]), user=await _user(jess), connection="openrouter").value == "sk-2"

    deleted = await jess.api.delete(f"/api/secrets/{added['id']}", headers=write_headers())
    assert (deleted.status_code, await jess.list()) == (200, [])
    # Nothing to undo: no undo brings a value back
    assert await jess.activity() == [
        ("you", 'Deleted "OpenRouter key" from your vault', "not_undoable"),
        ("you", 'Replaced "OpenRouter key" in your vault', "not_undoable"),
        ("you", 'Saved "OpenRouter key" in your vault', "not_undoable"),
    ]


async def _user(jess: Jess) -> UUID:
    return jess.vault.events(0)[0].user


async def test_each_use_is_recorded_once_by_the_worker(jess: Jess, database: Database, user_id: UUID) -> None:
    added = await jess.add()
    jess.vault.record_use(UUID(added["id"]), connection="openrouter", run=RUN, host=HOST)

    for _ in range(3):
        await record_pass(database, jess.secrets)

    assert await jess.activity() == [
        ("jess", f'Used "OpenRouter key" for openrouter, at {HOST}', "not_undoable"),
        ("you", 'Saved "OpenRouter key" in your vault', "not_undoable"),
    ]
    assert (await jess.list())[0]["last_used_at"] is not None
    assert jess.vault.events(0) == []
    async with database.transaction(user_id=user_id) as session:
        (use,) = (await session.execute(select(SecretUse))).scalars()
    assert (str(use.secret_id), use.connection, use.run_id, use.host) == (added["id"], "openrouter", RUN, HOST)


async def test_a_change_whose_request_was_cut_short_is_recorded_later(
    jess: Jess, database: Database, user_id: UUID
) -> None:
    # The vault saved it, and the request's transaction never committed
    jess.vault.store(user=user_id, details=details(space_id=RUN), value="sk-1")

    await record_pass(database, jess.secrets)

    # Its space was removed meanwhile
    assert [(secret["name"], secret["space_id"]) for secret in await jess.list()] == [("OpenRouter key", None)]


@pytest.mark.parametrize(
    "given",
    [
        {"name": "Key\x00"},
        {"scopes": ["read\x00"]},
        {"get_again": "Keys\x00"},
        {"expires_at": "0001-01-02T00:00:00Z"},
        {"expires_at": "9999-12-31T23:59:59-05:00"},
    ],
)
async def test_what_could_not_be_recorded_is_refused_before_the_vault_saves(jess: Jess, given: dict[str, Any]) -> None:
    body = details().model_dump(mode="json") | given

    refused = await jess.api.post("/api/secrets/fields", headers=write_headers(), json=body)

    assert refused.status_code == 422


async def test_a_new_value_with_an_expiry_out_of_range_is_refused(jess: Jess) -> None:
    path = f"/api/secrets/{(await jess.add())['id']}/fields"

    refused = await jess.api.post(path, headers=write_headers(), json={"expires_at": "0001-01-02T00:00:00Z"})

    assert refused.status_code == 422


async def test_no_answer_log_or_row_of_jess_holds_a_value(
    jess: Jess,
    migrated_database: ScratchDatabase,
    caplog: pytest.LogCaptureFixture,
    capsys: pytest.CaptureFixture[str],
) -> None:
    values = ["sk-saved-4f1d", "sk-again-9c2e", "sk-json-7a3b", "sk-out-2b8c", "sk-replaced-5e6f"]
    caplog.set_level(logging.DEBUG)
    with capture_logs() as events:
        path = await jess.open()
        saved = await jess.post_value(path, values[0])
        json_headers = VALUE_HEADERS | {"Content-Type": "application/json"}
        answers = [
            saved,
            await jess.post_value(path, values[1]),
            await jess.api.post(await jess.open(), headers=json_headers, json={"key": values[2]}),
            await jess.api.post(path, content=values[3], headers=VALUE_HEADERS | {"X-Jess-CSRF": "0"}),
            await jess.api.get("/api/activity"),
            await jess.api.get("/api/secrets"),
        ]
        await jess.replace(saved.json()["id"], values[4])

    assert [answer.status_code for answer in answers] == [200, 410, 422, 403, 200, 200]
    seen = repr(events) + caplog.text + "".join(capsys.readouterr()) + "".join(answer.text for answer in answers)
    assert [value for value in values if value in seen] == []
    with migrated_database.owner_connection() as owner:
        tables = [
            name for (name,) in owner.execute("SELECT tablename::text FROM pg_tables WHERE schemaname = 'public'")
        ]
        rows = "".join(str(owner.execute(f'SELECT to_jsonb(t)::text FROM "{t}" t').fetchall()) for t in tables)  # noqa: S608 # pyright: ignore[reportArgumentType, reportCallIssue]
        # Nor a hash of one: only the writes with a key have one, and a value's has none
        hashed = owner.execute("SELECT count(*) FROM idempotency_keys").fetchone()
    assert [value for value in values if value in rows] == []
    assert hashed == (3,)


async def test_nothing_reaches_the_vault_during_an_update(jess: Jess, database: Database) -> None:
    path = await jess.open()
    async with database.transaction(ignore_pause=True) as session:
        await set_pause(session, PauseState.READ_ONLY)

    refused = await jess.post_value(path, "sk-1")

    assert (refused.status_code, refused.json()["error"]) == (503, "updating")
    assert jess.vault.events(0) == []


async def test_without_the_vault_a_write_is_refused_and_the_list_still_answers(jess: Jess) -> None:
    added = await jess.add()
    jess.secrets._token_file = Path("nowhere")  # noqa: SLF001

    refused = await jess.api.delete(f"/api/secrets/{added['id']}", headers=write_headers())

    assert (refused.status_code, refused.json()["error"]) == (503, "secrets_unavailable")
    assert await jess.list() == [added]


async def _due_now(database: Database) -> None:
    """The warnings queued for later, due now."""
    async with database.transaction() as session:
        await session.execute(text("UPDATE procrastinate_jobs SET scheduled_at = now() WHERE status = 'todo'"))


async def test_a_secret_about_to_expire_asks_for_a_new_one_until_it_is_replaced(
    jess: Jess, database: Database, settings: JessSettings
) -> None:
    now = datetime.now(UTC)
    soon, later = now + WARN_BEFORE - timedelta(hours=1), now + timedelta(days=60)
    asking = await jess.add(name="Slack sign-in", standalone=False, expires_at=soon)
    quiet = await jess.add(name="Bucket key", expires_at=later)

    await run_worker(settings, wait=False, install_signal_handlers=False)

    (card,) = await jess.cards()
    assert (card["kind"], card["matter_key"]) == ("secrets.expiring", f"secrets.expiring:{asking['id']}")
    assert "Slack sign-in" in card["payload"]["title"]
    assert [option["label"] for option in card["payload"]["options"]] == ["Reconnect", "Leave it"]

    # Replaced: the card goes, and the warning of the expiry it no longer has says nothing
    await jess.replace(asking["id"])
    await jess.replace(quiet["id"])
    assert await jess.cards() == []
    await _due_now(database)
    await run_worker(settings, wait=False, install_signal_handlers=False)
    assert await jess.cards() == []


async def test_a_secret_used_all_day_outside_a_run_is_told_once_a_day(database: Database, user_id: UUID) -> None:
    """Such as the calendars' sign-in, every minute or two. In a run, each use is told."""
    first = added(user_id)

    def use(seq: int, day: int, run: UUID | None = None) -> SecretEvent:
        at = datetime(2026, 12, day, 10, seq, tzinfo=UTC)
        happened = Used(connection="openrouter", run=run, host=HOST)
        return SecretEvent(seq=seq, id=uuid.uuid7(), user=user_id, secret_id=first.secret_id, at=at, happened=happened)

    vault = FakeVault([first, use(2, 21), use(3, 21), use(4, 21, RUN), use(5, 21), use(6, 22), use(7, 22)])
    # The second pass finds the first one's events committed, and has the vault forget them all
    for _ in range(2):
        async with database.transaction(user_id=user_id) as session:
            await record_secret_events(session, vault)

    async with database.transaction(user_id=user_id) as session:
        told = (await session.execute(select(SecretUse.used_at, SecretUse.run_id).order_by(SecretUse.used_at))).all()
        (secret,) = await list_secrets(session)
    assert [(at.day, at.minute, run) for at, run in told] == [(21, 2, None), (21, 4, RUN), (22, 6, None)]
    assert secret.last_used_at == datetime(2026, 12, 22, 10, 7, tzinfo=UTC)
    assert vault.waiting == []
