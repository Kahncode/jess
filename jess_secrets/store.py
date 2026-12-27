"""
The vault's SQLite file: its schema, its transactions and its rows (tech §6.1).

`jess_secrets.vault` is what the service uses; `rotation` changes the master key. A value here is always encrypted, or
decrypted only in memory (`Row.unsealed`).
"""

import fcntl
import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from jess_secrets import events, kit
from jess_secrets.crypto import UnsealError, seal, secret_data, unseal
from jess_secrets.errors import DamagedSecretError, SecretNotFoundError, State, VaultClosedError

# Part of every value's associated data: a vault written by another version is never read as this one
VAULT_VERSION = 1
_FILE_MODE = 0o600
# The key `secrets` makes for itself (`jess_secrets.push`). Not a `Kind`, so no request of `jess` can name or save one
PUSH_KEY, OWN_CONNECTION = "push_key", "secrets"

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS meta (name TEXT PRIMARY KEY, value BLOB NOT NULL)",
    """CREATE TABLE IF NOT EXISTS secrets (
        id TEXT PRIMARY KEY,
        user_id TEXT NOT NULL,
        connection TEXT NOT NULL,
        kind TEXT NOT NULL,
        nonce BLOB NOT NULL,
        ciphertext BLOB NOT NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )""",
    # A rotation's new ciphertexts, beside the ones in use until the new key file is in place (jess_secrets.rotation)
    "CREATE TABLE IF NOT EXISTS rotation (id TEXT PRIMARY KEY, nonce BLOB NOT NULL, ciphertext BLOB NOT NULL)",
    events.SCHEMA,
    kit.SCHEMA,
)


@dataclass(frozen=True)
class Secret:
    value: str = field(repr=False)
    # The only places it may be sent
    allowed_hosts: frozenset[str]

    def content(self) -> bytes:
        return json.dumps({"value": self.value, "allowed_hosts": sorted(self.allowed_hosts)}).encode()


@dataclass(frozen=True)
class Row:
    id: UUID
    user: UUID
    connection: str
    kind: str
    nonce: bytes = b""
    ciphertext: bytes = b""

    def associated(self) -> bytes:
        return secret_data(VAULT_VERSION, self.user, self.connection, self.id, self.kind)

    def unsealed(self, key: bytes) -> Secret:
        try:
            content = json.loads(unseal(key, self.nonce, self.ciphertext, self.associated()))
            return Secret(value=content["value"], allowed_hosts=frozenset(content["allowed_hosts"]))
        except UnsealError, ValueError, KeyError, TypeError:
            raise DamagedSecretError from None


def has_encrypted_values(path: Path) -> bool:
    """
    Whether the vault holds any encrypted value, its key check included, read without writing anything.

    A file that can't be read counts as holding some: a new key is never generated over what might be data.
    """
    if not os.path.lexists(path):
        return False
    try:
        with closing(sqlite3.connect(f"{path.absolute().as_uri()}?mode=ro", uri=True)) as db:
            if not _has_schema(db):
                return db.execute("SELECT count(*) FROM sqlite_master").fetchone()[0] != 0
            secrets = db.execute("SELECT count(*) FROM secrets").fetchone()[0]
            checks = db.execute("SELECT count(*) FROM meta WHERE name = 'key_check'").fetchone()[0]
    except sqlite3.Error:
        return True
    return secrets + checks > 0


def _has_schema(db: sqlite3.Connection) -> bool:
    names = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    return {"meta", "secrets"} <= names


def read_row(db: sqlite3.Connection, secret_id: UUID) -> Row:
    found = db.execute(
        "SELECT id, user_id, connection, kind, nonce, ciphertext FROM secrets WHERE id = ?", (str(secret_id),)
    ).fetchone()
    if found is None:
        raise SecretNotFoundError
    try:
        return Row(UUID(found[0]), UUID(found[1]), found[2], found[3], found[4], found[5])
    except ValueError, TypeError:
        raise DamagedSecretError from None


def all_rows(db: sqlite3.Connection) -> list[Row]:
    """Every secret, the oldest first."""
    try:
        ids = [UUID(secret_id) for (secret_id,) in db.execute("SELECT id FROM secrets ORDER BY id").fetchall()]
    except ValueError, AttributeError:
        raise DamagedSecretError from None
    return [read_row(db, secret_id) for secret_id in ids]


def owned_row(db: sqlite3.Connection, secret_id: UUID, user: UUID) -> Row:
    row = read_row(db, secret_id)
    if row.user != user or row.kind == PUSH_KEY:
        raise SecretNotFoundError
    return row


def insert_row(db: sqlite3.Connection, key: bytes, row: Row, secret: Secret, now: str) -> None:
    """Add a secret, encrypted for this row: whatever nonce and ciphertext `row` has aren't used."""
    nonce, ciphertext = seal(key, secret.content(), row.associated())
    db.execute(
        "INSERT INTO secrets VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (str(row.id), str(row.user), row.connection, row.kind, nonce, ciphertext, now, now),
    )


@contextmanager
def transaction(path: Path, *, create: bool = False) -> Iterator[sqlite3.Connection]:
    """One connection per unit of work, its writes in one transaction that waits for the others."""
    if create:
        # Owner-only from the start, whatever the umask; never through a symlink
        os.close(os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC, _FILE_MODE))
    with _connection(path) as db:
        try:
            # A deleted value's bytes are overwritten, not left in free pages
            db.execute("PRAGMA secure_delete = ON")
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.execute("COMMIT")
        except BaseException:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise


@contextmanager
def _connection(path: Path) -> Iterator[sqlite3.Connection]:
    if not os.path.lexists(path):
        # Gone since the vault was opened: never a new, empty one in its place
        raise VaultClosedError(State.DAMAGED)
    with closing(sqlite3.connect(path, timeout=5, isolation_level=None)) as db:
        yield db


def copy_file(path: Path, to: Path) -> None:
    """Copy the whole vault to a new file, as it is at one moment even while values are written."""
    os.close(os.open(to, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, _FILE_MODE))
    with _connection(path) as source, closing(sqlite3.connect(to)) as copy:
        source.backup(copy)


def now_text() -> str:
    return datetime.now(UTC).isoformat()


@contextmanager
def vault_lock(path: Path, *, alone: bool = False) -> Iterator[None]:
    """
    Hold the vault's folder: together with the others that use the vault, or `alone`, for a rotation.

    A process keeps the master key in memory, so none may write with the old one while a rotation replaces it. With
    `alone`, BlockingIOError when another process holds it; otherwise this waits for a rotation to end. On the folder:
    closing a second handle of the file itself would drop SQLite's own locks.
    """
    folder = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        fcntl.flock(folder, fcntl.LOCK_EX | fcntl.LOCK_NB if alone else fcntl.LOCK_SH)
        yield
    finally:
        os.close(folder)
