"""
The vault: secrets encrypted with the master key, in their own SQLite file in `vault/` (tech §6.1, §1.13).

Each row holds a secret's nonce and ciphertext beside what it is bound to: its user, its connection and its kind,
which are its associated data with its id and the vault version. A key-check row, a known value encrypted with the
key, tells a wrong key apart from damaged data. Values are only ever decrypted for their own connection (`use`), by
the code of `secrets` itself: the service never returns one. A secret's allowed hosts are encrypted with its value, so
changing them in the file, or in a copy of it, breaks the secret instead of sending it elsewhere.

Every change, and every use, also writes an event in the same transaction (`jess_secrets.events`), which `jess` records
in the inventory and in Activity.
"""

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid7

from pydantic import AwareDatetime

from jess_secrets import events
from jess_secrets.crypto import UnsealError, key_check_data, seal, secret_data, unseal
from jess_secrets.errors import (
    DamagedSecretError,
    SecretNotFoundError,
    State,
    VaultClosedError,
    VaultError,
    WrongConnectionError,
)
from shared.secrets_contract import Added, Happened, Removed, Replaced, SecretDetails, SecretEvent, Used

# Part of every value's associated data: a vault written by another version is never read as this one
VAULT_VERSION = 1
KEY_CHECK = b"the jess vault key"
_FILE_MODE = 0o600

_SCHEMA = (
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
    events.SCHEMA,
)


@dataclass(frozen=True)
class Secret:
    value: str = field(repr=False)
    # The only places it may be sent
    allowed_hosts: frozenset[str]

    def content(self) -> bytes:
        return json.dumps({"value": self.value, "allowed_hosts": sorted(self.allowed_hosts)}).encode()


@dataclass(frozen=True)
class _Row:
    id: UUID
    user: UUID
    connection: str
    kind: str
    nonce: bytes
    ciphertext: bytes

    def associated(self) -> bytes:
        return secret_data(VAULT_VERSION, self.user, self.connection, self.id, self.kind)

    def unsealed(self, key: bytes) -> Secret:
        try:
            content = json.loads(unseal(key, self.nonce, self.ciphertext, self.associated()))
            return Secret(value=content["value"], allowed_hosts=frozenset(content["allowed_hosts"]))
        except UnsealError, ValueError, KeyError, TypeError:
            raise DamagedSecretError from None


class Vault:
    def __init__(self, path: Path, key: bytes | None, state: State) -> None:
        self._path = path
        self._key = key if state is State.OPEN else None
        self.state = state

    @classmethod
    def open(cls, path: Path, key: bytes | None) -> Vault:
        """Open the vault with this key, writing its key check the first time. Never raises for a bad vault."""
        if key is None:
            return cls(path, None, State.KEY_MISSING)
        try:
            state = _check_key(path, key)
        except sqlite3.DatabaseError, OSError:
            # OSError: a symlink, a folder or a file this user can't read and write in the vault's place
            state = State.DAMAGED
        return cls(path, key, state)

    def store(self, *, user: UUID, details: SecretDetails, value: str) -> UUID:
        key = self._open_key()
        secret_id, now = uuid7(), _now()
        content = Secret(value, frozenset(details.allowed_hosts)).content()
        associated = secret_data(VAULT_VERSION, user, details.connection, secret_id, details.kind)
        nonce, ciphertext = seal(key, content, associated)
        with _transaction(self._path) as db:
            db.execute(
                "INSERT INTO secrets VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (str(secret_id), str(user), details.connection, details.kind, nonce, ciphertext, now, now),
            )
            events.write_event(db, user=user, secret_id=secret_id, at=now, happened=Added(secret=details))
        return secret_id

    def replace(self, secret_id: UUID, value: str, *, user: UUID, expires_at: AwareDatetime | None = None) -> None:
        """A new value for the secret, bound as it was, for the same hosts, under a new nonce."""
        key, now = self._open_key(), _now()
        with _transaction(self._path) as db:
            row = _owned(db, secret_id, user)
            content = Secret(value, row.unsealed(key).allowed_hosts).content()
            nonce, ciphertext = seal(key, content, row.associated())
            db.execute(
                "UPDATE secrets SET nonce = ?, ciphertext = ?, updated_at = ? WHERE id = ?",
                (nonce, ciphertext, now, str(secret_id)),
            )
            events.write_event(db, user=user, secret_id=secret_id, at=now, happened=Replaced(expires_at=expires_at))

    def delete(self, secret_id: UUID, *, user: UUID) -> None:
        self._open_key()
        with _transaction(self._path) as db:
            _owned(db, secret_id, user)
            db.execute("DELETE FROM secrets WHERE id = ?", (str(secret_id),))
            events.write_event(db, user=user, secret_id=secret_id, at=_now(), happened=Removed())

    def use(self, secret_id: UUID, *, user: UUID, connection: str) -> Secret:
        """The secret, for its own connection only. The broker's: its value never leaves `secrets` but to its hosts."""
        key = self._open_key()
        with _transaction(self._path) as db:
            row = _read(db, secret_id)
        if (row.user, row.connection) != (user, connection):
            raise WrongConnectionError
        return row.unsealed(key)

    def record_use(self, secret_id: UUID, *, connection: str, run: UUID | None, host: str) -> None:
        """Write a use down, before it happens: nothing is sent when it can't be."""
        happened: Happened = Used(connection=connection, run=run, host=host)
        with _transaction(self._path) as db:
            user = _read(db, secret_id).user
            events.write_event(db, user=user, secret_id=secret_id, at=_now(), happened=happened)

    def events(self, after: int) -> list[SecretEvent]:
        self._open_key()
        with _transaction(self._path) as db:
            return events.read_events(db, after)

    def forget_events(self, up_to: int) -> None:
        self._open_key()
        with _transaction(self._path) as db:
            events.forget_events(db, up_to)

    def write_snapshot(self, path: Path) -> None:
        """A copy of the whole vault, still encrypted, as it is at one moment even while values are written (tech §2.8)."""
        key = self._open_key()
        os.close(os.open(path, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, _FILE_MODE))
        with _connection(self._path) as source, closing(sqlite3.connect(path)) as copy:
            source.backup(copy)
        if (state := Vault.open(path, key).state) is not State.OPEN:
            msg = f"the snapshot can't be opened: {state}"
            raise sqlite3.DatabaseError(msg)

    def check_open(self) -> None:
        self._open_key()

    def check_owner(self, secret_id: UUID, user: UUID) -> None:
        self._open_key()
        with _transaction(self._path) as db:
            _owned(db, secret_id, user)

    def _open_key(self) -> bytes:
        if self._key is None:
            raise VaultClosedError(self.state)
        return self._key


def _check_key(path: Path, key: bytes) -> State:
    with _transaction(path, create=True) as db:
        for statement in _SCHEMA:
            db.execute(statement)
        meta = dict(db.execute("SELECT name, value FROM meta").fetchall())
        if not meta and db.execute("SELECT count(*) FROM secrets").fetchone()[0] == 0:
            nonce, ciphertext = seal(key, KEY_CHECK, key_check_data(VAULT_VERSION))
            db.executemany(
                "INSERT INTO meta VALUES (?, ?)",
                [("version", str(VAULT_VERSION)), ("key_check_nonce", nonce), ("key_check", ciphertext)],
            )
            return State.OPEN
    if meta.get("version") != str(VAULT_VERSION) or "key_check" not in meta or "key_check_nonce" not in meta:
        return State.DAMAGED
    try:
        checked = unseal(key, meta["key_check_nonce"], meta["key_check"], key_check_data(VAULT_VERSION))
    except UnsealError:
        # A key that still decrypts a secret is the right one: the key check itself is damaged
        return State.DAMAGED if _decrypts_a_secret(path, key) else State.WRONG_KEY
    return State.OPEN if checked == KEY_CHECK else State.DAMAGED


def _decrypts_a_secret(path: Path, key: bytes) -> bool:
    with _transaction(path) as db:
        ids = [row[0] for row in db.execute("SELECT id FROM secrets")]
        for secret_id in ids:
            try:
                row = _read(db, UUID(secret_id))
                unseal(key, row.nonce, row.ciphertext, row.associated())
            except UnsealError, VaultError, ValueError, TypeError, AttributeError:
                continue
            return True
    return False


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


def _read(db: sqlite3.Connection, secret_id: UUID) -> _Row:
    found = db.execute(
        "SELECT id, user_id, connection, kind, nonce, ciphertext FROM secrets WHERE id = ?", (str(secret_id),)
    ).fetchone()
    if found is None:
        raise SecretNotFoundError
    try:
        return _Row(UUID(found[0]), UUID(found[1]), found[2], found[3], found[4], found[5])
    except ValueError, TypeError:
        raise DamagedSecretError from None


def _owned(db: sqlite3.Connection, secret_id: UUID, user: UUID) -> _Row:
    row = _read(db, secret_id)
    if row.user != user:
        raise SecretNotFoundError
    return row


@contextmanager
def _transaction(path: Path, *, create: bool = False) -> Iterator[sqlite3.Connection]:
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


def _now() -> str:
    return datetime.now(UTC).isoformat()
