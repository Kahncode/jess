"""
The off-site copy (tech §2.8, D63): what changed and nothing else, never over anything, and a key that stays put.

The copy alone on a fake bucket, then Jess's API and routine with the real `secrets` service.
"""

import json
import logging
import os
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import httpx2
import pytest
from fastapi import FastAPI
from httpx2 import ASGITransport, AsyncClient, Response
from sqlalchemy import select
from structlog.testing import capture_logs

from jess.api.main import create_app
from jess.api.sessions import SESSION_COOKIE
from jess.commands.backups import off_site as routine
from jess.commands.runs.registry import RunResult
from jess.commands.secrets.client import SecretsClient
from jess.db.database import Database
from jess.db.time_models import Routine
from jess.settings import JessSettings
from jess.worker.first_backup import first_backup_pass
from jess.worker.main import run_worker
from jess.worker.secret_events import record_pass
from jess_secrets.bucket import save_bucket
from jess_secrets.crypto import new_key
from jess_secrets.off_site import OffSite
from jess_secrets.vault import Vault
from shared.secrets_contract import VALUE_MEDIA_TYPE, CopyProblem, Kind
from tests.conftest import ADDRESS, signed_in_token, write_headers
from tests.fake_bucket import BUCKET, FakeBucket, refusal
from tests.secrets_service import TOKEN, client_of, details, service
from tests.test_recovery_kit import _routes

NOW = datetime(2026, 12, 23, 14, 0, tzinfo=UTC)
USER = UUID("01900000-0000-7000-8000-000000000001")
SENTINEL = "db/basebackups_005/base_02_backup_stop_sentinel.json"
VALUE_HEADERS = {"Origin": ADDRESS, "X-Jess-CSRF": "1", "Content-Type": VALUE_MEDIA_TYPE}


class Server:
    """The local backups, the vault with the bucket, and the copy."""

    def __init__(self, root: Path) -> None:
        self.backups = root / "backups"
        self.vault_folder = root / "vault"
        self.vault_folder.mkdir(parents=True)
        self.vault = Vault.open(self.vault_folder / "vault.db", new_key())
        self.bucket = FakeBucket()
        self.client = httpx2.AsyncClient(transport=httpx2.MockTransport(self.bucket))
        self.off_site = self.restarted()

    def restarted(self) -> OffSite:
        return OffSite(self.vault, self.client, self.backups, clock=lambda: NOW)

    def write(self, path: str, text: str, *, minutes_ago: float = 10) -> None:
        file = self.backups / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text, encoding="utf-8")
        at = (NOW - timedelta(minutes=minutes_ago)).timestamp()
        os.utime(file, (at, at))

    def write_settled(self, path: str, text: str) -> None:
        """Old by any clock: the real service has its own, not `NOW`."""
        self.write(path, text)
        os.utime(self.backups / path, (0, 0))


@pytest.fixture
async def server(tmp_path: Path) -> Server:
    server = Server(tmp_path / "srv jess é")
    server.write("db/wal_005/01 é.zst", "changes")
    server.write(SENTINEL, "whole", minutes_ago=5)
    server.write("db/basebackups_005/base_02/part_1.tar.zst", "part", minutes_ago=6)
    await save_bucket(server.vault, server.client, USER, BUCKET.model_dump_json())
    server.bucket.calls.clear()
    return server


async def test_what_changed_is_copied_once_a_backup_s_last_file_last(server: Server) -> None:
    view = await server.off_site.copy(USER)

    assert server.bucket.sent == [
        "jess/db/wal_005/01 é.zst",
        "jess/db/basebackups_005/base_02/part_1.tar.zst",
        f"jess/{SENTINEL}",
    ]
    assert (view.copied_at, view.problem, view.copying) == (NOW, None, False)
    assert view.size_bytes == sum(len(body) for body in server.bucket.objects.values())

    server.bucket.calls.clear()
    for off_site in (server.off_site, server.restarted()):
        await off_site.copy(USER)
    assert server.bucket.calls == []  # nothing changed: nothing at all is asked of the bucket


async def test_nothing_there_is_sent_again_after_the_state_is_lost(server: Server) -> None:
    before = await server.off_site.copy(USER)
    server.bucket.calls.clear()
    (server.vault_folder / "off-site.db").write_text("damaged", encoding="utf-8")

    after = await server.restarted().copy(USER)

    assert (server.bucket.sent, after.size_bytes, after.problem) == ([], before.size_bytes, None)


async def test_a_file_that_changed_goes_beside_the_one_there_and_a_deleted_one_stays(server: Server) -> None:
    server.write("vault/vault-2026-12-23.db", "first")
    await server.off_site.copy(USER)
    server.write("vault/vault-2026-12-23.db", "second", minutes_ago=2)
    (server.backups / "db/wal_005/01 é.zst").unlink()
    server.bucket.calls.clear()

    await server.off_site.copy(USER)

    held = {key: body for key, body in server.bucket.objects.items() if "vault-" in key}
    assert sorted(held.values()) == [b"first", b"second"]
    assert held["jess/vault/vault-2026-12-23.db"] == b"first"
    assert "jess/db/wal_005/01 é.zst" in server.bucket.objects


async def test_a_file_being_written_waits_for_the_next_copy(server: Server) -> None:
    server.write("db/wal_005/02.zst", "half", minutes_ago=0.5)
    server.write("vault/.vault.db.writing", "half")

    await server.off_site.copy(USER)

    assert len(server.bucket.sent) == 3


@pytest.mark.parametrize(
    ("answer", "problem"),
    [(refusal(403, "AccessDenied"), CopyProblem.REFUSED), (Response(503), CopyProblem.NO_ANSWER)],
)
async def test_a_copy_that_fails_says_why_and_goes_on_from_there(
    server: Server, answer: Response, problem: CopyProblem
) -> None:
    server.bucket.refuses["PUT"] = answer
    failed = await server.off_site.copy(USER)
    assert (failed.problem, failed.copied_at) == (problem, None)
    # It stopped at the first: the backup's last file is never there alone
    assert len(server.bucket.sent) == 1

    del server.bucket.refuses["PUT"]
    assert (await server.off_site.copy(USER)).problem is None
    assert f"jess/{SENTINEL}" in server.bucket.objects


async def test_backups_that_can_t_be_read_are_a_failure(server: Server) -> None:
    server.backups.rename(server.backups.with_name("elsewhere"))

    assert (await server.off_site.copy(USER)).problem is CopyProblem.LOCAL


@pytest.mark.parametrize(("minutes", "expected"), [(60, "15:00"), (15, "14:45"), (1440, "00:00")])
def test_copies_come_at_round_times(
    settings: JessSettings, monkeypatch: pytest.MonkeyPatch, minutes: int, expected: str
) -> None:
    backups = settings.backups.model_copy(update={"off_site_every_minutes": minutes})
    monkeypatch.setattr(routine, "get_settings", lambda: settings.model_copy(update={"backups": backups}))

    after = datetime(2026, 12, 23, 14, 30, tzinfo=UTC)

    assert f"{routine.next_copy(after):%H:%M}" == expected
    assert routine.next_copy(after) > after


@dataclass
class Jess:
    app: FastAPI
    api: AsyncClient
    secrets: FastAPI
    server: Server

    async def set_up(self) -> Response:
        opened = await self.api.post("/api/backups/bucket/fields", headers=write_headers())
        path = opened.json()["path"]
        return await self.api.post(path, headers=VALUE_HEADERS, content=BUCKET.model_dump_json().encode())

    def client(self) -> SecretsClient:
        return client_of(self.secrets, self.server.vault_folder)


@pytest.fixture
async def jess(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[Jess]:
    async with database.transaction(user_id=user_id) as session:
        token = await signed_in_token(session)
    server = Server(tmp_path / "srv jess é")
    server.write_settled(SENTINEL, "whole")
    secrets = service(server.vault, server.bucket, server.backups)
    app = create_app(settings)
    await app.state.secrets.close()
    app.state.secrets = client_of(secrets, server.vault_folder)
    async with AsyncClient(transport=ASGITransport(app), base_url=ADDRESS, cookies={SESSION_COOKIE: token}) as client:
        yield Jess(app, client, secrets, server)
    await app.state.secrets.close()
    await app.state.database.close()


async def test_a_bucket_is_set_up_then_copied_to_by_itself(
    jess: Jess, settings: JessSettings, database: Database, user_id: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(routine, "SecretsClient", lambda _: jess.client())
    assert (await jess.api.get("/api/backups")).json()["bucket"] is None
    jess.server.bucket.refuses["GET"] = refusal(403, "AccessDenied")
    refused = await jess.set_up()
    assert (refused.status_code, refused.json()["error"]) == (422, "bucket_refused")
    assert refused.json()["test"] == {"write_read": "cannot_read"}
    assert (await jess.api.get("/api/secrets")).json() == []

    del jess.server.bucket.refuses["GET"]
    assert (await jess.set_up()).json()["name"] == "Backup bucket key"
    await first_backup_pass(database, datetime.now(UTC))
    await run_worker(settings, wait=False, install_signal_handlers=False)

    bucket = (await jess.api.get("/api/backups")).json()["bucket"]
    assert (bucket["address"], bucket["name"], bucket["problem"]) == (BUCKET.address, BUCKET.name, None)
    assert bucket["copied_at"] is not None
    assert f"jess/{SENTINEL}" in jess.server.bucket.objects
    async with database.transaction(user_id=user_id) as session:
        on = select(Routine.name).where(Routine.name == routine.ROUTINE.name)
        assert (await session.execute(on)).scalar_one_or_none()

        jess.server.write_settled("db/wal_005/02.zst", "more")
        jess.server.bucket.refuses["PUT"] = refusal(403, "AccessDenied")
        failed = await routine.copy_off_site(session, jess.app.state.secrets)
    assert failed.result is RunResult.FAILED


async def test_no_other_field_takes_a_bucket(jess: Jess, user_id: UUID) -> None:
    """A bucket, or the heartbeat's addresses, saved without its test would pass by default."""
    tested = (details("backups", Kind.BUCKET_KEY), details("heartbeat", Kind.HEARTBEAT_URL))
    new = [("/api/secrets/fields", each.model_dump(mode="json")) for each in tested]
    saved = (await jess.set_up()).json()["id"]

    for path, body in (*new, (f"/api/secrets/{saved}/fields", {})):
        refused = await jess.api.post(path, headers=write_headers(), json=body)
        assert (refused.status_code, refused.json()["error"]) == (422, "invalid_value")
    assert jess.server.vault.ids(user_id, Kind.BUCKET_KEY) == [UUID(saved)]


async def test_the_bucket_key_is_never_outside_secrets(
    jess: Jess, database: Database, user_id: UUID, caplog: pytest.LogCaptureFixture
) -> None:
    """
    Not in an answer of any route, a log, the requests kept to be repeated, the vault's folder or the bucket.

    After a refused setup, one that worked, a copy, and one that fails with an error that quotes the key.
    """
    caplog.set_level(logging.DEBUG)
    with capture_logs() as events:
        jess.server.bucket.refuses["GET"] = refusal(403, "AccessDenied")
        answers = [await jess.set_up()]
        del jess.server.bucket.refuses["GET"]
        answers.append(await jess.set_up())
        copied = await jess.app.state.secrets.copy_to_bucket(user_id)
        jess.server.write_settled("db/wal_005/02.zst", "more")
        jess.server.bucket.refuses["PUT"] = refusal(403, "AccessDenied")
        failed = await jess.app.state.secrets.copy_to_bucket(user_id)
        await record_pass(database, jess.app.state.secrets)
        answers += [
            await jess.api.request(method, path, headers=write_headers(), json={}) for method, path in _routes(jess.app)
        ]
        credential = {"Authorization": f"Bearer {TOKEN}"}
        async with AsyncClient(transport=ASGITransport(jess.secrets), base_url="http://secrets") as client:
            for method, path in _routes(jess.secrets):
                answers.append(
                    await client.request(
                        method, f"{path}?user={user_id}", headers=credential, json={"user": str(user_id)}
                    )
                )

    assert (copied.problem, failed.problem) == (None, CopyProblem.REFUSED)
    paths = {answer.request.url.path for answer in answers}
    assert {"/api/backups", "/api/secrets", "/bucket", "/bucket/copy", "/events"} <= paths
    seen = repr(events) + caplog.text + "".join(answer.text + repr(answer.headers) for answer in answers)
    assert BUCKET.key not in seen + repr(copied) + repr(failed) + await _kept_requests(database)
    kept = [path.read_bytes() for path in jess.server.vault_folder.iterdir()] + [*jess.server.bucket.objects.values()]
    assert not [content for content in kept if BUCKET.key.encode() in content]


async def _kept_requests(database: Database) -> str:
    async with database.transaction() as session:
        connection = await (await session.connection()).get_raw_connection()
        driver = connection.driver_connection
        assert driver is not None
        cursor = await driver.execute("SELECT query_to_xml('SELECT * FROM idempotency_keys', true, true, '')::text")
        return json.dumps(await cursor.fetchone())
