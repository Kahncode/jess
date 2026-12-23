"""
The vault: secrets encrypted with the master key, in their own SQLite file in `vault/` (tech §6.1, §1.13).

Each row holds a secret's nonce and ciphertext beside what it is bound to: its user, its connection and its kind,
which are its associated data with its id and the vault version. A key-check row, a known value encrypted with the
key, tells a wrong key apart from damaged data. Values are only ever decrypted for their own connection (`use`), by
the code of `secrets` itself: the service never returns one. A secret's allowed hosts are encrypted with its value, so
changing them in the file, or in a copy of it, breaks the secret instead of sending it elsewhere.

Every change, and every use, also writes an event in the same transaction (`jess_secrets.events`), which `jess` records
in the inventory and in Activity.

The recovery kit's version is kept with them (`jess_secrets.kit`): a change of what it holds makes a new one, in the
same transaction. The file and its rows are `jess_secrets.store`'s.
"""

import sqlite3
from pathlib import Path
from uuid import UUID, uuid7

from pydantic import AwareDatetime

from jess_secrets import events, kit
from jess_secrets.crypto import UnsealError, key_check_data, seal, secret_data, unseal
from jess_secrets.errors import SecretHeldError, State, VaultClosedError, VaultError, WrongConnectionError
from jess_secrets.store import (
    SCHEMA,
    VAULT_VERSION,
    Secret,
    all_rows,
    copy_file,
    now_text,
    owned_row,
    read_row,
    transaction,
)
from shared.secrets_contract import (
    Added,
    Happened,
    Held,
    Kind,
    RecoveryKit,
    Removed,
    Replaced,
    SecretDetails,
    SecretEvent,
    Used,
)

KEY_CHECK = b"the jess vault key"


class Vault:
    def __init__(self, path: Path, key: bytes | None, state: State) -> None:
        self.path = path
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

    def store(
        self,
        *,
        user: UUID,
        details: SecretDetails,
        value: str,
        secret_id: UUID | None = None,
        instead_of: UUID | None = None,
    ) -> UUID:
        """
        Add a secret.

        `secret_id`: the one it had in a vault that was lost; never one this vault holds. `instead_of`: one deleted in
        the same transaction, whose place it takes.
        """
        key = self._open_key()
        secret_id, now = secret_id or uuid7(), now_text()
        if details.kind is Kind.BUCKET_KEY:
            kit.bucket_of(value)
        content = Secret(value, frozenset(details.allowed_hosts)).content()
        associated = secret_data(VAULT_VERSION, user, details.connection, secret_id, details.kind)
        nonce, ciphertext = seal(key, content, associated)
        with transaction(self.path) as db:
            if instead_of is not None:
                _delete(db, instead_of, user, now)
            if db.execute("SELECT 1 FROM secrets WHERE id = ?", (str(secret_id),)).fetchone():
                raise SecretHeldError
            db.execute(
                "INSERT INTO secrets VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (str(secret_id), str(user), details.connection, details.kind, nonce, ciphertext, now, now),
            )
            events.write_event(db, user=user, secret_id=secret_id, at=now, happened=Added(secret=details))
            _kit_follows(db, details.kind, now)
        return secret_id

    def replace(self, secret_id: UUID, value: str, *, user: UUID, expires_at: AwareDatetime | None = None) -> None:
        """A new value for the secret, bound as it was, for the same hosts, under a new nonce."""
        key, now = self._open_key(), now_text()
        with transaction(self.path) as db:
            row = owned_row(db, secret_id, user)
            if row.kind == Kind.BUCKET_KEY:
                kit.bucket_of(value)
            content = Secret(value, row.unsealed(key).allowed_hosts).content()
            nonce, ciphertext = seal(key, content, row.associated())
            db.execute(
                "UPDATE secrets SET nonce = ?, ciphertext = ?, updated_at = ? WHERE id = ?",
                (nonce, ciphertext, now, str(secret_id)),
            )
            events.write_event(db, user=user, secret_id=secret_id, at=now, happened=Replaced(expires_at=expires_at))
            _kit_follows(db, row.kind, now)

    def delete(self, secret_id: UUID, *, user: UUID) -> None:
        self._open_key()
        now = now_text()
        with transaction(self.path) as db:
            _kit_follows(db, _delete(db, secret_id, user, now), now)

    def ids(self, user: UUID, kind: Kind) -> list[UUID]:
        """The user's secrets of a kind, the oldest first."""
        self._open_key()
        with transaction(self.path) as db:
            return [row.id for row in all_rows(db) if (row.user, row.kind) == (user, kind)]

    def use(self, secret_id: UUID, *, user: UUID, connection: str) -> Secret:
        """The secret, for its own connection only. The broker's: its value never leaves `secrets` but to its hosts."""
        key = self._open_key()
        with transaction(self.path) as db:
            row = read_row(db, secret_id)
        if (row.user, row.connection) != (user, connection):
            raise WrongConnectionError
        return row.unsealed(key)

    def record_use(self, secret_id: UUID, *, connection: str, run: UUID | None, host: str) -> None:
        """Write a use down, before it happens: nothing is sent when it can't be."""
        happened: Happened = Used(connection=connection, run=run, host=host)
        with transaction(self.path) as db:
            user = read_row(db, secret_id).user
            events.write_event(db, user=user, secret_id=secret_id, at=now_text(), happened=happened)

    def held(self, user: UUID) -> list[Held]:
        """The user's secrets in the vault: which, and when each was last saved."""
        self._open_key()
        with transaction(self.path) as db:
            rows = db.execute("SELECT id, updated_at FROM secrets WHERE user_id = ? ORDER BY id", (str(user),))
            return [Held(id=UUID(secret_id), saved_at=saved_at) for secret_id, saved_at in rows]

    def events(self, after: int) -> list[SecretEvent]:
        self._open_key()
        with transaction(self.path) as db:
            return events.read_events(db, after)

    def forget_events(self, up_to: int) -> None:
        self._open_key()
        with transaction(self.path) as db:
            events.forget_events(db, up_to)

    def write_snapshot(self, path: Path) -> None:
        """A copy of the whole vault, still encrypted, as it is at one moment even while values are written (tech §2.8)."""
        key = self._open_key()
        copy_file(self.path, path)
        if (state := Vault.open(path, key).state) is not State.OPEN:
            msg = f"the snapshot can't be opened: {state}"
            raise sqlite3.DatabaseError(msg)

    def recovery_kit(self) -> RecoveryKit:
        """Its version and whether it was saved: never what it holds."""
        self._open_key()
        with transaction(self.path) as db:
            return kit.read(db)

    def check_code(self, code: str) -> RecoveryKit:
        self._open_key()
        with transaction(self.path) as db:
            return kit.check(db, code, now_text())

    def write_kit(self, last: str) -> str:
        """The kit itself, master key included: for `python -m jess secrets recovery-kit` alone, never for a route."""
        key = self._open_key()
        with transaction(self.path) as db:
            buckets = [row for row in all_rows(db) if row.kind == Kind.BUCKET_KEY]
            bucket = kit.bucket_of(buckets[-1].unsealed(key).value) if buckets else None
            return kit.write(db, key, bucket, last, now_text())

    def check_open(self) -> None:
        self._open_key()

    def check_owner(self, secret_id: UUID, user: UUID) -> None:
        self._open_key()
        with transaction(self.path) as db:
            owned_row(db, secret_id, user)

    def _open_key(self) -> bytes:
        if self._key is None:
            raise VaultClosedError(self.state)
        return self._key


def _delete(db: sqlite3.Connection, secret_id: UUID, user: UUID, now: str) -> str:
    """Delete a secret of the user's. Its kind."""
    row = owned_row(db, secret_id, user)
    db.execute("DELETE FROM secrets WHERE id = ?", (str(secret_id),))
    events.write_event(db, user=user, secret_id=secret_id, at=now, happened=Removed())
    return row.kind


def _kit_follows(db: sqlite3.Connection, kind: str, now: str) -> None:
    """The kit holds the bucket's key: a change of it makes a new version."""
    if kind == Kind.BUCKET_KEY:
        kit.changed(db, now)


def _check_key(path: Path, key: bytes) -> State:
    with transaction(path, create=True) as db:
        for statement in SCHEMA:
            db.execute(statement)
        meta = _meta(db)
        if not meta and db.execute("SELECT count(*) FROM secrets").fetchone()[0] == 0:
            db.execute("INSERT INTO meta VALUES ('version', ?)", (str(VAULT_VERSION),))
            _write_key_check(db, key, "key_check")
            meta = _meta(db)
        if meta.get("version") != str(VAULT_VERSION):
            return State.DAMAGED
        state = _state_of(meta, key, "key_check")
        if state is State.OPEN:
            _drop_rotation(db)
        elif _state_of(meta, key, "next_key_check") is State.OPEN:
            state = _finish_rotation(db)
        if state is State.OPEN:
            kit.start(db, now_text())
        if state is State.WRONG_KEY and _decrypts_a_secret(db, key):
            # A key that still decrypts a secret is the right one: the key check itself is damaged
            return State.DAMAGED
        return state


def _meta(db: sqlite3.Connection) -> dict[str, bytes]:
    return dict(db.execute("SELECT name, value FROM meta").fetchall())


def _state_of(meta: dict[str, bytes], key: bytes, name: str) -> State:
    if name not in meta or f"{name}_nonce" not in meta:
        return State.DAMAGED
    try:
        checked = unseal(key, meta[f"{name}_nonce"], meta[name], key_check_data(VAULT_VERSION))
    except UnsealError:
        return State.WRONG_KEY
    return State.OPEN if checked == KEY_CHECK else State.DAMAGED


def _write_key_check(db: sqlite3.Connection, key: bytes, name: str) -> None:
    nonce, ciphertext = seal(key, KEY_CHECK, key_check_data(VAULT_VERSION))
    db.executemany("INSERT INTO meta VALUES (?, ?)", [(f"{name}_nonce", nonce), (name, ciphertext)])


def prepare_key_check(db: sqlite3.Connection, key: bytes) -> None:
    """The next key's own check, which tells that a rotation got as far as its key file (`jess_secrets.rotation`)."""
    _write_key_check(db, key, "next_key_check")


def _drop_rotation(db: sqlite3.Connection) -> None:
    """The old key is still the vault's: what a rotation prepared is of no use."""
    db.execute("DELETE FROM rotation")
    db.execute("DELETE FROM meta WHERE name IN ('next_key_check', 'next_key_check_nonce')")


def _finish_rotation(db: sqlite3.Connection) -> State:
    """The new key's file is in place: its ciphertexts come into use, all of them or none."""
    db.execute(
        "UPDATE secrets SET (nonce, ciphertext) = (SELECT nonce, ciphertext FROM rotation WHERE rotation.id = secrets.id)"
    )
    db.execute("DELETE FROM meta WHERE name IN ('key_check', 'key_check_nonce')")
    db.execute("UPDATE meta SET name = substr(name, 6) WHERE name IN ('next_key_check', 'next_key_check_nonce')")
    _drop_rotation(db)
    kit.start(db, now_text())
    kit.changed(db, now_text())
    return State.OPEN


def _decrypts_a_secret(db: sqlite3.Connection, key: bytes) -> bool:
    for (secret_id,) in db.execute("SELECT id FROM secrets").fetchall():
        try:
            row = read_row(db, UUID(secret_id))
            unseal(key, row.nonce, row.ciphertext, row.associated())
        except UnsealError, VaultError, ValueError, TypeError, AttributeError:
            continue
        return True
    return False
