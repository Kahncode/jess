"""The local backups (tech §2.8): the last 7 nights kept, a vault snapshot that opens, and a night that fails says so."""

import hashlib
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Event
from typing import Any
from uuid import UUID

import pytest
from httpx2 import AsyncClient
from sqlalchemy import func, select

from jess.commands.backups import nightly
from jess.commands.runs.registry import RunResult
from jess.commands.secrets.client import SecretsClient
from jess.commands.sources import files
from jess.data_lfs import objects_in_bundle
from jess.data_repo import Area, DataRepo
from jess.db.database import Database
from jess.db.time_models import Routine, Run
from jess.settings import BackupsSettings, DataSettings, JessSettings, SourcesSettings
from jess.worker.first_backup import first_backup_pass
from jess.worker.main import run_worker
from jess_backups.nightly import is_due
from jess_secrets.crypto import new_key
from jess_secrets.vault import Vault
from shared.backups import DamagedObjectError, keep_object, kept_objects, nightly_file
from tests.conftest import ScratchDatabase
from tests.secrets_service import client_of, details, service

NOW = datetime(2026, 12, 23, 3, 0, tzinfo=UTC)
USER = UUID("01900000-0000-7000-8000-000000000001")
VALUE = "sk-the-value"
PICTURE = b"\x89PNG\x00" * 100


class Server:
    """An instance's folders, its vault with one secret, and the `secrets` service on it."""

    def __init__(self, root: Path) -> None:
        self.root = root
        for name in (
            "data",
            "vault",
            "backups/db/basebackups_005",
            "backups/vault",
            "backups/data",
            "sources",
            "backups/sources",
        ):
            (root / name).mkdir(parents=True)
        self.key = new_key()
        self.vault = Vault.open(root / "vault" / "vault.db", self.key)
        self.secret = self.vault.store(user=USER, details=details("backups"), value=VALUE)
        self.secrets = self.client()

    def client(self) -> SecretsClient:
        return client_of(service(self.vault, backups=self.root / "backups"), self.root)

    def full_backup_ended(self, at: datetime) -> None:
        ending = self.root / "backups/db/basebackups_005/base_000000010000000000000002_backup_stop_sentinel.json"
        ending.write_text(json.dumps({"FinishTime": f"{at:%Y-%m-%dT%H:%M:%S.%f}Z"}), encoding="utf-8")

    def files(self, folder: str) -> list[str]:
        return sorted(path.name for path in (self.root / "backups" / folder).iterdir())


@pytest.fixture
def server(tmp_path: Path) -> Server:
    return Server(tmp_path / "srv jess é")


@pytest.fixture
def settings(migrated_database: ScratchDatabase, server: Server, monkeypatch: pytest.MonkeyPatch) -> JessSettings:
    copies = server.root / "backups"
    backups = BackupsSettings(data=copies / "data", database=copies / "db", sources=copies / "sources")
    data = DataSettings(root=server.root / "data")
    kept = {"backups": backups, "data": data, "sources": SourcesSettings(root=server.root / "sources")}
    settings = migrated_database.settings().model_copy(update=kept)
    monkeypatch.setattr(files, "get_settings", lambda: settings)
    return settings


def _fail_half_way(folder: Path, now: datetime) -> None:
    msg = "disk full"
    with nightly_file(folder, "vault.db", now) as path:
        path.write_text("half", encoding="utf-8")
        raise OSError(msg)


def test_the_last_7_nights_stay_and_a_night_that_fails_removes_none(tmp_path: Path) -> None:
    folder = tmp_path / "backups é"
    folder.mkdir()
    (folder / "notes.txt").touch()
    for night in range(10):
        # Twice in a night: one backup
        for _ in range(2):
            with nightly_file(folder, "vault.db", NOW - timedelta(days=9 - night)) as path:
                path.write_text(f"night {night}", encoding="utf-8")
    kept = [f"vault-2026-12-{day}.db" for day in range(17, 24)]
    assert sorted(path.name for path in folder.iterdir()) == ["notes.txt", *kept]

    with pytest.raises(OSError, match="disk full"):
        _fail_half_way(folder, NOW + timedelta(days=1))

    assert sorted(path.name for path in folder.iterdir()) == ["notes.txt", *kept]


def test_a_large_file_is_kept_in_parts_and_counts_only_when_all_are_there(tmp_path: Path) -> None:
    source, folder = tmp_path / "picture", tmp_path / "lfs é"
    source.write_bytes(PICTURE)
    sha256 = hashlib.sha256(PICTURE).hexdigest()
    with pytest.raises(DamagedObjectError):
        keep_object(source, folder, "0" * 64, part_bytes=200)
    assert list(folder.iterdir()) == []

    keep_object(source, folder, sha256, part_bytes=200)

    parts = kept_objects(folder)[sha256]
    assert [part.stat().st_size for part in parts] == [200, 200, 100]
    assert b"".join(part.read_bytes() for part in parts) == PICTURE
    parts[1].unlink()
    assert kept_objects(folder) == {}


@pytest.fixture
def connecting(monkeypatch: pytest.MonkeyPatch) -> Event:
    """Set once the code opens a database: a snapshot of it has begun."""
    connecting, connect = Event(), sqlite3.connect

    def signalled(*args: Any, **kwargs: Any) -> sqlite3.Connection:  # noqa: ANN401
        connecting.set()
        return connect(*args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", signalled)
    return connecting


def test_a_vault_snapshot_taken_while_values_are_written_opens_and_decrypts(
    server: Server, tmp_path: Path, connecting: Event
) -> None:
    snapshot, vault = tmp_path / "snapshot é.db", server.root / "vault" / "vault.db"
    with ThreadPoolExecutor() as pool, closing(sqlite3.connect(vault, isolation_level=None)) as writer:
        writer.execute("PRAGMA cache_size = 1")
        writer.execute("BEGIN IMMEDIATE")
        writer.execute("UPDATE secrets SET ciphertext = ?", (b"half-way",))
        writer.execute("CREATE TABLE more AS SELECT zeroblob(1000000)")  # more than the cache: the file gets it all
        assert b"half-way" in vault.read_bytes()

        connecting.clear()
        taken = pool.submit(server.vault.write_snapshot, snapshot)
        taken.add_done_callback(lambda _: connecting.set())  # a copy made without SQLite is over
        assert connecting.wait(10)
        writer.execute("ROLLBACK")
        taken.result(10)
    opened = Vault.open(snapshot, server.key)
    assert opened.use(server.secret, user=USER, connection="backups").value == VALUE
    assert snapshot.stat().st_mode & 0o777 == 0o600
    assert VALUE.encode() not in snapshot.read_bytes()


@pytest.mark.parametrize(
    ("last", "due"),
    [
        (None, True),
        (datetime(2026, 12, 22, 1, 59, tzinfo=UTC), True),
        (datetime(2026, 12, 22, 2, 1, tzinfo=UTC), False),
    ],
    ids=["none-yet", "last-night-missed", "made"],
)
def test_a_full_backup_is_due_once_a_night_and_made_up_for(last: datetime | None, due: bool) -> None:  # noqa: FBT001
    before_tonight = datetime(2026, 12, 23, 1, 0, tzinfo=UTC)
    assert is_due(before_tonight, last, hour=2) is due
    assert is_due(before_tonight + timedelta(hours=1), last, hour=2)


async def test_a_night_backs_up_the_files_and_the_vault_and_checks_the_database(  # noqa: PLR0913, PLR0917 - what it stands on
    server: Server,
    settings: JessSettings,
    database: Database,
    user_id: UUID,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    server.full_backup_ended(NOW - timedelta(hours=1))
    picture = Path("files", "garden", "pictüre.png")
    repo, new = DataRepo(server.root / "data"), DataRepo(tmp_path / "new sérver")
    repo.create()
    (repo.root / picture).parent.mkdir(parents=True)
    (repo.root / picture).write_bytes(PICTURE)
    repo.commit(Area.FILES, "add a picture")

    def keep_while_another_is_saved(*given: Any) -> None:  # noqa: ANN401
        keep_object(*given)
        (repo.root / picture).with_name("later.png").write_bytes(PICTURE + b"later")
        repo.commit(Area.FILES, "add another")

    monkeypatch.setattr(nightly, "keep_object", keep_while_another_is_saved)

    async with database.transaction(user_id=user_id) as session:
        outcome = await nightly.back_up(session, settings, server.secrets, NOW)

    assert outcome.result is RunResult.SILENT, outcome.output
    assert server.files("data") == ["data-2026-12-23.bundle", "lfs"]
    copies = server.root / "backups" / "data"
    new.root.mkdir()
    new.restore(copies / "data-2026-12-23.bundle", copies / "lfs")
    assert (new.root / picture).read_bytes() == PICTURE
    # What was saved meanwhile is in the backup whole, or not at all
    (tmp_path / "work").mkdir()
    pointed = objects_in_bundle(copies / "data-2026-12-23.bundle", tmp_path / "work")
    assert pointed <= kept_objects(copies / "lfs").keys()
    [snapshot] = (server.root / "backups" / "vault").iterdir()
    assert Vault.open(snapshot, server.key).use(server.secret, user=USER, connection="backups").value == VALUE


@pytest.mark.parametrize("part", ["database", "vault", "data"])
async def test_a_part_that_fails_fails_the_night_and_the_others_are_still_made(
    server: Server, settings: JessSettings, database: Database, user_id: UUID, part: str
) -> None:
    server.full_backup_ended(NOW - timedelta(days=3 if part == "database" else 0))
    if part != "database":
        (server.root / "backups" / part).rmdir()

    async with database.transaction(user_id=user_id) as session:
        outcome = await nightly.back_up(session, settings, server.secrets, NOW)

    assert outcome.result is RunResult.FAILED
    assert outcome.output.count("backup") + outcome.output.count("backed up") >= 1
    assert all(len(server.files(other)) == 1 for other in {"vault", "data"} - {part})


async def test_the_nightly_backup_goes_on_by_itself_once_one_worked(
    server: Server, settings: JessSettings, database: Database, user_id: UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(nightly, "get_settings", lambda: settings)
    monkeypatch.setattr(nightly, "SecretsClient", lambda _: server.client())
    now = datetime.now(UTC)

    async def tries() -> tuple[int, int]:
        async with database.transaction(user_id=user_id) as session:
            runs = select(func.count()).select_from(Run).where(Run.routine == nightly.ROUTINE.name)
            on = select(func.count()).select_from(Routine).where(Routine.name == nightly.ROUTINE.name)
            return (await session.execute(runs)).scalar_one(), (await session.execute(on)).scalar_one()

    # No full backup of the database yet: it failed, and isn't tried again at once
    assert not await first_backup_pass(database, now)
    await run_worker(settings, wait=False, install_signal_handlers=False)
    assert not await first_backup_pass(database, now)
    assert await tries() == (1, 0)

    server.full_backup_ended(now)
    assert not await first_backup_pass(database, now + timedelta(minutes=6))
    await run_worker(settings, wait=False, install_signal_handlers=False)

    assert await tries() == (2, 1)
    # Turned on, it is never tried again; the pass goes on, for the bucket there may be one day
    assert not await first_backup_pass(database, now + timedelta(minutes=12))
    assert await tries() == (2, 1)


async def test_settings_reads_when_the_last_local_backup_was(server: Server, api: AsyncClient) -> None:
    assert (await api.get("/api/backups")).json()["on_server_at"] is None

    server.full_backup_ended(NOW)

    read = (await api.get("/api/backups")).json()["on_server_at"]
    assert datetime.fromisoformat(read) >= NOW
