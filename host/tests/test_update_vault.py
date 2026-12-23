"""The vault's file in the updater's snapshot, and its way back (tech §1.10): real SQLite files."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Event
from typing import Any

import pytest
from jess_host.update.ports import UpdateError
from jess_host.update.system import SystemInstance


@pytest.fixture
def root(tmp_path: Path) -> Path:
    root = tmp_path / "jess é"
    (root / "vault").mkdir(parents=True)
    return root


def write(root: Path, value: str) -> None:
    with closing(sqlite3.connect(root / "vault" / "vault.db")) as vault, vault:
        vault.execute("CREATE TABLE IF NOT EXISTS secrets (value TEXT)")
        vault.execute("DELETE FROM secrets")
        vault.execute("INSERT INTO secrets VALUES (?)", (value,))


def read(path: Path) -> list[tuple[str]]:
    with closing(sqlite3.connect(path)) as vault:
        return vault.execute("SELECT value FROM secrets").fetchall()


@pytest.fixture
def connecting(monkeypatch: pytest.MonkeyPatch) -> Event:
    """Set once the code opens a database: a snapshot of it has begun."""
    connecting, connect = Event(), sqlite3.connect

    def signalled(*args: Any, **kwargs: Any) -> sqlite3.Connection:  # noqa: ANN401
        connecting.set()
        return connect(*args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", signalled)
    return connecting


def test_a_rollback_restores_the_vault_as_the_snapshot_took_it_while_it_was_written(
    root: Path, tmp_path: Path, connecting: Event
) -> None:
    instance, snapshot, vault = SystemInstance(root), tmp_path / "snapshot é", root / "vault" / "vault.db"
    write(root, "before")
    with ThreadPoolExecutor() as pool, closing(sqlite3.connect(vault, isolation_level=None)) as writer:
        writer.execute("PRAGMA cache_size = 1")
        writer.execute("BEGIN IMMEDIATE")
        writer.execute("UPDATE secrets SET value = 'half-way'")
        writer.execute("CREATE TABLE more AS SELECT zeroblob(1000000)")  # more than the cache: the file gets it all
        assert b"half-way" in vault.read_bytes()

        connecting.clear()
        taken = pool.submit(instance.copy_vault, snapshot)
        taken.add_done_callback(lambda _: connecting.set())  # a copy made without SQLite is over
        assert connecting.wait(10)
        writer.execute("ROLLBACK")
        taken.result(10)
    write(root, "the failed release's")
    vault.with_name("vault.db-journal").write_bytes(b"left by a write cut short")

    instance.restore_vault(snapshot)
    instance.restore_vault(snapshot)  # an interrupted rollback runs again

    assert read(vault) == [("before",)]
    assert [path.name for path in vault.parent.iterdir()] == ["vault.db"]
    assert vault.stat().st_mode & 0o777 == 0o600


def test_a_server_without_a_vault_yet_can_be_updated_and_rolled_back(root: Path, tmp_path: Path) -> None:
    instance = SystemInstance(root)
    instance.copy_vault(tmp_path / "snapshot")

    instance.restore_vault(tmp_path / "snapshot")

    assert list((root / "vault").iterdir()) == []


def test_a_damaged_vault_is_kept_as_it_is(root: Path, tmp_path: Path) -> None:
    (root / "vault" / "vault.db").write_bytes(b"not a database" * 100)

    SystemInstance(root).copy_vault(tmp_path / "snapshot")

    assert (tmp_path / "snapshot" / "vault.db").read_bytes() == b"not a database" * 100


def test_a_link_in_the_vault_s_place_is_never_followed(root: Path, tmp_path: Path) -> None:
    (tmp_path / "root's file").write_text("root's alone", encoding="utf-8")
    (root / "vault" / "vault.db").symlink_to(tmp_path / "root's file")

    with pytest.raises(UpdateError):
        SystemInstance(root).copy_vault(tmp_path / "snapshot")
