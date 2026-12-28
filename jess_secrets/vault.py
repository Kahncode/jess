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
from collections.abc import Callable
from pathlib import Path
from uuid import UUID, uuid7

from pydantic import AwareDatetime

from jess_secrets import events, kit
from jess_secrets.crypto import seal
from jess_secrets.errors import (
    DamagedSecretError,
    SecretHeldError,
    SecretNotFoundError,
    State,
    VaultClosedError,
    WrongConnectionError,
)
from jess_secrets.key_check import check_key
from jess_secrets.store import (
    OWN_CONNECTION,
    PUSH_KEY,
    Row,
    Secret,
    all_rows,
    copy_file,
    insert_row,
    now_text,
    owned_row,
    read_row,
    transaction,
)
from shared.secrets_contract import (
    Access,
    Added,
    Bucket,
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
            state = check_key(path, key)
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
        with transaction(self.path) as db:
            if instead_of is not None:
                _delete(db, instead_of, user, now)
            if db.execute("SELECT 1 FROM secrets WHERE id = ?", (str(secret_id),)).fetchone():
                raise SecretHeldError
            row = Row(secret_id, user, details.connection, details.kind)
            insert_row(db, key, row, Secret(value, frozenset(details.allowed_hosts)), now)
            events.write_event(db, user=user, secret_id=secret_id, at=now, happened=Added(secret=details))
            _kit_follows(db, details.kind, now)
        return secret_id

    def replace(  # noqa: PLR0913 - what may change of one
        self,
        secret_id: UUID,
        value: str,
        *,
        user: UUID,
        expires_at: AwareDatetime | None = None,
        access: Access | None = None,
        told: bool = True,
    ) -> None:
        """
        A new value for the secret, bound as it was, for the same hosts, under a new nonce.

        `access`: what it may do now, and at which hosts, when that changed. `told`: off for a token its service renewed
        by itself: nobody changed anything, and it would fill Activity.
        """
        key, now = self._open_key(), now_text()
        with transaction(self.path) as db:
            row = owned_row(db, secret_id, user)
            if row.kind == Kind.BUCKET_KEY:
                kit.bucket_of(value)
            hosts = frozenset(access.allowed_hosts) if access else row.unsealed(key).allowed_hosts
            nonce, ciphertext = seal(key, Secret(value, hosts).content(), row.associated())
            db.execute(
                "UPDATE secrets SET nonce = ?, ciphertext = ?, updated_at = ? WHERE id = ?",
                (nonce, ciphertext, now, str(secret_id)),
            )
            if told:
                happened = Replaced(expires_at=expires_at, access=access)
                events.write_event(db, user=user, secret_id=secret_id, at=now, happened=happened)
            _kit_follows(db, row.kind, now)

    def delete(self, secret_id: UUID, *, user: UUID) -> None:
        self._open_key()
        now = now_text()
        with transaction(self.path) as db:
            _kit_follows(db, _delete(db, secret_id, user, now), now)

    def delete_connection(self, connection: str, *, user: UUID) -> list[UUID]:
        """Delete every secret of a connection, all or none. Their ids."""
        self._open_key()
        now = now_text()
        with transaction(self.path) as db:
            ids = [row.id for row in all_rows(db) if (row.user, row.connection) == (user, connection)]
            for secret_id in ids:
                _kit_follows(db, _delete(db, secret_id, user, now), now)
        return ids

    def ids(self, user: UUID, kind: Kind) -> list[UUID]:
        """The user's secrets of a kind, the oldest first."""
        self._open_key()
        with transaction(self.path) as db:
            return [row.id for row in all_rows(db) if (row.user, row.kind) == (user, kind)]

    def connections(self, user: UUID, kind: Kind) -> set[str]:
        """The user's connections with a secret of a kind."""
        self._open_key()
        with transaction(self.path) as db:
            return {row.connection for row in all_rows(db) if (row.user, row.kind) == (user, kind)}

    def find(self, *, user: UUID, connection: str, kind: Kind) -> UUID | None:
        """The connection's secret of a kind, the newest if there were several."""
        self._open_key()
        with transaction(self.path) as db:
            its = (user, connection, kind)
            return next((row.id for row in reversed(all_rows(db)) if (row.user, row.connection, row.kind) == its), None)

    def use(self, secret_id: UUID, *, user: UUID, connection: str) -> Secret:
        """The secret, for its own connection only. The broker's: its value never leaves `secrets` but to its hosts."""
        key = self._open_key()
        with transaction(self.path) as db:
            row = read_row(db, secret_id)
        if (row.user, row.connection) != (user, connection) or row.kind == PUSH_KEY:
            raise WrongConnectionError
        return row.unsealed(key)

    def push_key(self, user: UUID, make: Callable[[], str]) -> str:
        """The key that signs the user's notifications, made the first time. For `jess_secrets.push` alone, never answered."""
        key = self._open_key()
        with transaction(self.path) as db:
            for row in all_rows(db):
                if (row.user, row.kind) == (user, PUSH_KEY):
                    try:
                        return row.unsealed(key).value
                    except DamagedSecretError:
                        # It isn't yours to give again: a new one takes its place, and each device subscribes again
                        db.execute("DELETE FROM secrets WHERE id = ?", (str(row.id),))
            value = make()
            insert_row(db, key, Row(uuid7(), user, OWN_CONNECTION, PUSH_KEY), Secret(value, frozenset()), now_text())
        return value

    def kind_of(self, secret_id: UUID, *, user: UUID) -> str:
        self._open_key()
        with transaction(self.path) as db:
            return owned_row(db, secret_id, user).kind

    def record_use(self, secret_id: UUID, *, connection: str, run: UUID | None, host: str) -> None:
        """Write a use down, before it happens: nothing is sent when it can't be."""
        happened: Happened = Used(connection=connection, run=run, host=host)
        with transaction(self.path) as db:
            user = read_row(db, secret_id).user
            events.write_event(db, user=user, secret_id=secret_id, at=now_text(), happened=happened)

    def held(self, user: UUID) -> list[Held]:
        """The user's secrets in the vault, but the key `secrets` made: which, and when each was last saved."""
        self._open_key()
        with transaction(self.path) as db:
            query = "SELECT id, updated_at FROM secrets WHERE user_id = ? AND kind != ? ORDER BY id"
            rows = db.execute(query, (str(user), PUSH_KEY))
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
            return kit.write(db, key, _bucket(db, key), last, now_text())

    def bucket(self) -> Bucket:
        """The backup bucket, its key included: for `python -m jess secrets fetch` alone, never for a route."""
        key = self._open_key()
        with transaction(self.path) as db:
            if (bucket := _bucket(db, key)) is None:
                raise SecretNotFoundError
        return bucket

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


def _bucket(db: sqlite3.Connection, key: bytes) -> Bucket | None:
    buckets = [row for row in all_rows(db) if row.kind == Kind.BUCKET_KEY]
    return kit.bucket_of(buckets[-1].unsealed(key).value) if buckets else None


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
