"""
The outside heartbeat (tech §1.15, D63): no sign while a check fails, and addresses that never leave `secrets`.

Jess's API and its worker's pass with the real `secrets` service, and an invented heartbeat service outside.
"""

import logging
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from pathlib import Path
from uuid import UUID

import httpx2
import pytest
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient, Response
from sqlalchemy import text
from structlog.testing import capture_logs

from jess.api.main import create_app
from jess.api.sessions import SESSION_COOKIE
from jess.commands.secrets.client import SecretsClient, SecretsUnavailableError, VaultCannotOpenError
from jess.db.database import Database
from jess.settings import JessSettings, SecretsSettings
from jess.worker.heartbeat import WorkerStaleError, heartbeat_pass
from jess.worker.secret_events import record_pass
from jess.worker.tick import record_tick
from jess_secrets.bucket import save_bucket
from jess_secrets.crypto import new_key
from jess_secrets.vault import Vault
from shared.heartbeat_contract import Heartbeat
from shared.secrets_contract import VALUE_MEDIA_TYPE, Kind
from tests.conftest import ADDRESS, signed_in_token, write_headers
from tests.fake_bucket import BUCKET, FakeBucket
from tests.secrets_service import TOKEN, client_of, service
from tests.test_off_site import _kept_requests
from tests.test_recovery_kit import _routes

HOST = "ping.example.com"
ALIVE, BACKUPS = "alive-4f1d", "backups-9c2e"
ADDRESSES = Heartbeat(alive=f"https://{HOST}/{ALIVE}", backups=f"https://{HOST}/{BACKUPS}")
VALUE_HEADERS = {"Origin": ADDRESS, "X-Jess-CSRF": "1", "Content-Type": VALUE_MEDIA_TYPE}
STALE_AFTER = 60


@dataclass
class Outside:
    """The bucket, and a service with a check per address: what it was sent, and what it answers instead."""

    bucket: FakeBucket = field(default_factory=FakeBucket)
    pings: list[str] = field(default_factory=list)
    answers: dict[str, Callable[[], Response]] = field(default_factory=dict)

    def __call__(self, request: httpx2.Request) -> Response:
        if request.url.host == BUCKET.address:
            return self.bucket(request)
        assert (request.method, request.url.host) == ("GET", HOST)
        check = request.url.path.removeprefix("/")
        self.pings.append(check)
        return self.answers.get(check, lambda: Response(200, text="OK"))()


@dataclass
class Jess:
    app: FastAPI
    api: AsyncClient
    database: Database
    user: UUID
    folder: Path
    outside: Outside = field(default_factory=Outside)

    def start_secrets(self, name: str, key: bytes) -> Vault:
        folder = self.folder / name
        for each in (folder, self.folder / "backups"):
            each.mkdir(exist_ok=True)
        self.vault = Vault.open(folder / "vault.db", key)
        self.secrets = service(self.vault, self.outside, self.folder / "backups")
        self.app.state.secrets = client_of(self.secrets, self.folder)
        return self.vault

    @property
    def client(self) -> SecretsClient:
        return self.app.state.secrets

    async def set_up(self, value: str = ADDRESSES.model_dump_json()) -> Response:
        opened = await self.api.post("/api/backups/heartbeat/fields", headers=write_headers())
        return await self.api.post(opened.json()["path"], headers=VALUE_HEADERS, content=value.encode())

    async def heartbeat(self) -> dict[str, str | None] | None:
        return (await self.api.get("/api/backups")).json()["heartbeat"]

    async def beat(self, client: SecretsClient | None = None) -> None:
        await heartbeat_pass(self.database, client or self.client, STALE_AFTER)


@pytest.fixture
async def jess(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[Jess]:
    async with database.transaction(user_id=user_id) as session:
        token = await signed_in_token(session)
    await record_tick(database)
    app = create_app(settings)
    await app.state.secrets.close()
    async with AsyncClient(transport=ASGITransport(app), base_url=ADDRESS, cookies={SESSION_COOKIE: token}) as client:
        jess = Jess(app, client, database, user_id, tmp_path)
        jess.start_secrets("vault é", new_key())
        yield jess
    await app.state.secrets.close()
    await app.state.database.close()


async def _add_bucket(jess: Jess) -> None:
    client = httpx2.AsyncClient(transport=httpx2.MockTransport(jess.outside.bucket))
    await save_bucket(jess.vault, client, jess.user, BUCKET.model_dump_json())


async def test_each_sign_goes_to_its_own_check(jess: Jess) -> None:
    await _add_bucket(jess)
    await jess.beat()
    await jess.client.copy_to_bucket(jess.user)
    assert (jess.outside.pings, await jess.heartbeat()) == ([], None)  # none is set up

    assert (await jess.set_up()).json()["name"] == "Heartbeat addresses"
    assert sorted(jess.outside.pings) == [ALIVE, BACKUPS]
    before = await jess.heartbeat()
    assert before is not None
    jess.outside.pings.clear()

    await jess.beat()
    after = await jess.heartbeat()
    assert after is not None
    assert jess.outside.pings == [ALIVE]
    assert (after["alive_at"] != before["alive_at"], after["backups_at"]) == (True, before["backups_at"])

    await jess.client.copy_to_bucket(jess.user)
    assert jess.outside.pings == [ALIVE, BACKUPS]
    assert (await jess.heartbeat() or {})["backups_at"] != before["backups_at"]


@pytest.mark.parametrize(
    "tick", ["DELETE FROM worker_ticks", "UPDATE worker_ticks SET ticked_at = now() - interval '61 s'"]
)
async def test_no_sign_goes_out_while_the_worker_does_not_tick(jess: Jess, tick: str) -> None:
    await jess.set_up()
    jess.outside.pings.clear()
    async with jess.database.transaction() as session:
        await session.execute(text(tick))

    with pytest.raises(WorkerStaleError):
        await jess.beat()

    assert jess.outside.pings == []


async def test_no_sign_goes_out_while_the_database_or_secrets_does_not_answer(
    jess: Jess, settings: JessSettings
) -> None:
    await jess.set_up()
    jess.outside.pings.clear()
    nowhere = settings.database.model_copy(update={"url": "postgresql://jess@127.0.0.1:1/jess"})
    database = Database(type(nowhere).model_validate(nowhere.model_dump()))
    with pytest.raises(Exception, match="connection"):
        await heartbeat_pass(database, jess.client, STALE_AFTER)
    await database.close()
    with pytest.raises(SecretsUnavailableError):
        await jess.beat(SecretsClient(SecretsSettings()))
    jess.start_secrets("vault é", new_key())  # the wrong key
    with pytest.raises(VaultCannotOpenError):
        await jess.beat()

    assert jess.outside.pings == []


async def test_a_copy_that_fails_sends_no_sign_and_a_sign_that_fails_leaves_the_copy(jess: Jess) -> None:
    await _add_bucket(jess)
    await jess.set_up()
    jess.outside.pings.clear()
    (jess.folder / "backups").rename(jess.folder / "elsewhere")
    assert (await jess.client.copy_to_bucket(jess.user)).problem is not None
    assert jess.outside.pings == []

    (jess.folder / "elsewhere").rename(jess.folder / "backups")
    jess.outside.answers[BACKUPS] = lambda: Response(503)
    last = await jess.heartbeat()
    copied = await jess.client.copy_to_bucket(jess.user)

    assert (copied.problem, copied.copied_at is not None, jess.outside.pings) == (None, True, [BACKUPS])
    assert await jess.heartbeat() == last


def _down() -> Response:
    raise httpx2.ConnectError(ADDRESSES.backups)


@pytest.mark.parametrize(
    ("answer", "problem"),
    [
        (_down, "no_answer"),
        (lambda: Response(503), "no_answer"),
        (lambda: Response(404), "no_check"),
        (lambda: Response(200, text="OK (not found)"), "no_check"),
    ],
    ids=["down", "failing", "404", "not-found"],
)
async def test_addresses_a_test_sign_does_not_reach_are_not_saved(
    jess: Jess, answer: Callable[[], Response], problem: str
) -> None:
    jess.outside.answers[BACKUPS] = answer

    refused = await jess.set_up()

    assert (refused.status_code, refused.json()["error"]) == (422, "heartbeat_refused")
    assert refused.json()["test"] == {"alive": None, "backups": problem}
    assert jess.vault.ids(jess.user, Kind.HEARTBEAT_URL) == []


@pytest.mark.parametrize(
    ("backups", "error"),
    [
        (ADDRESSES.alive, "heartbeat_refused"),
        (f"http://{HOST}/{BACKUPS}", "invalid_value"),
        (f"https://user@{HOST}/{BACKUPS}", "invalid_value"),
        ("not an address", "invalid_value"),
    ],
)
async def test_one_check_for_both_or_an_address_not_https_is_refused(jess: Jess, backups: str, error: str) -> None:
    value = {"alive": ADDRESSES.alive, "backups": backups}

    refused = await jess.set_up(httpx2.Request("POST", "http://x", json=value).content.decode())

    assert (refused.status_code, refused.json()["error"]) == (422, error)
    assert jess.vault.ids(jess.user, Kind.HEARTBEAT_URL) == []


async def test_new_addresses_take_the_place_of_the_old_and_lost_ones_come_back(jess: Jess) -> None:
    first = (await jess.set_up()).json()["id"]
    assert (await jess.set_up()).json()["id"] == first
    await record_pass(jess.database, jess.client)

    jess.start_secrets("new vault", new_key())
    await record_pass(jess.database, jess.client)
    [lost] = (await jess.api.get("/api/secrets")).json()
    assert lost["missing_since"] is not None

    back = (await jess.set_up()).json()
    assert (back["id"], back["back_at"] is not None) == (first, True)


async def test_the_addresses_are_never_outside_secrets(jess: Jess, caplog: pytest.LogCaptureFixture) -> None:
    """Not in an answer of any route, a log, the requests kept to be repeated or a file, whatever became of the pings."""
    caplog.set_level(logging.DEBUG)
    # As `configure_logging` sets it: its line per request holds the address
    caplog.set_level(logging.WARNING, logger="httpx2")
    await _add_bucket(jess)
    with capture_logs() as events:
        jess.outside.answers[BACKUPS] = _down
        answers = [await jess.set_up(), await jess.set_up(ADDRESSES.model_dump_json().replace("https", "http"))]
        jess.outside.answers.clear()
        answers.append(await jess.set_up())
        jess.outside.answers = {ALIVE: _down, BACKUPS: _down}
        await jess.client.copy_to_bucket(jess.user)
        await record_pass(jess.database, jess.client)
        answers += [
            await jess.api.request(method, path, headers=write_headers(), json={}) for method, path in _routes(jess.app)
        ]
        credential = {"Authorization": f"Bearer {TOKEN}"}
        async with AsyncClient(transport=ASGITransport(jess.secrets), base_url="http://secrets") as client:
            for method, path in _routes(jess.secrets):
                url, body = f"{path}?user={jess.user}", {"user": str(jess.user)}
                answers.append(await client.request(method, url, headers=credential, json=body))

    assert {"/api/backups", "/heartbeat", "/heartbeat/alive"} <= {answer.request.url.path for answer in answers}
    seen = repr(events) + caplog.text + "".join(answer.text + repr(answer.headers) for answer in answers)
    seen += await _kept_requests(jess.database)
    kept = b"".join(path.read_bytes() for path in jess.vault.path.parent.iterdir())
    assert [secret for secret in (ALIVE, BACKUPS) if secret in seen or secret.encode() in kept] == []
