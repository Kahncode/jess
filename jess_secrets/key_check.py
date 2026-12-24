"""Whether a key is the vault's: its key check, and the end of a rotation that got as far as its key file (tech §6.1)."""

import sqlite3
from pathlib import Path
from uuid import UUID

from jess_secrets import kit
from jess_secrets.crypto import UnsealError, key_check_data, seal, unseal
from jess_secrets.errors import State, VaultError
from jess_secrets.store import SCHEMA, VAULT_VERSION, now_text, read_row, transaction

KEY_CHECK = b"the jess vault key"


def check_key(path: Path, key: bytes) -> State:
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
