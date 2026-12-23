"""The vault's encryption: each value bound to its row, and a wrong key told apart from damaged data (tech §6.1)."""

import sqlite3
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from uuid import UUID

import pytest

from jess_secrets.crypto import new_key
from jess_secrets.errors import DamagedSecretError, State, WrongConnectionError
from jess_secrets.vault import Vault
from shared.secrets_contract import Kind
from tests.secrets_service import details

USER = UUID("01900000-0000-7000-8000-000000000001")
OTHER_USER = UUID("01900000-0000-7000-8000-000000000002")


@pytest.fixture
def path(tmp_path: Path) -> Path:
    folder = tmp_path / "vault é"
    folder.mkdir()
    return folder / "vault.db"


def _sql(path: Path, statement: str, parameters: dict[str, str] | None = None) -> None:
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(statement, parameters or {})


@pytest.mark.parametrize(
    ("change", "user", "connection"),
    [
        # Another row's nonce and ciphertext copied over this one's
        (("UPDATE secrets SET (nonce, ciphertext) = (SELECT nonce, ciphertext FROM secrets WHERE id = :other) "
          "WHERE id = :id"), USER, "gmail"),
        ("UPDATE secrets SET connection = 'slack' WHERE id = :id", USER, "slack"),
        ("UPDATE secrets SET kind = 'card' WHERE id = :id", USER, "gmail"),
        ("UPDATE secrets SET user_id = :other_user WHERE id = :id", OTHER_USER, "gmail"),
    ],
    ids=["another-row", "another-connection", "another-kind", "another-user"],
)  # fmt: skip
def test_a_value_moved_to_another_row_or_connection_fails_to_decrypt(
    path: Path, change: str, user: UUID, connection: str
) -> None:
    vault = Vault.open(path, new_key())
    secret_id = vault.store(user=USER, details=details("gmail", Kind.OAUTH_TOKEN), value="gmail-token")
    other = vault.store(user=USER, details=details("slack", Kind.BOT_TOKEN), value="slack-token")
    _sql(path, change, {"id": str(secret_id), "other": str(other), "other_user": str(OTHER_USER)})

    with pytest.raises(DamagedSecretError):
        vault.use(secret_id, user=user, connection=connection)


def test_a_secret_is_used_for_its_own_connection_only(path: Path) -> None:
    vault = Vault.open(path, new_key())
    secret_id = vault.store(user=USER, details=details("gmail", Kind.OAUTH_TOKEN), value="gmail-token")

    assert vault.use(secret_id, user=USER, connection="gmail").value == "gmail-token"
    with pytest.raises(WrongConnectionError):
        vault.use(secret_id, user=USER, connection="slack")
    with pytest.raises(WrongConnectionError):
        vault.use(secret_id, user=OTHER_USER, connection="gmail")


def test_a_wrong_key_is_a_wrong_key_and_damaged_data_is_damaged(path: Path) -> None:
    key = new_key()
    vault = Vault.open(path, key)
    secret_id = vault.store(user=USER, details=details("gmail", Kind.OAUTH_TOKEN), value="gmail-token")

    assert Vault.open(path, new_key()).state is State.WRONG_KEY
    # The right key: the vault opens, and the one damaged value says so
    _sql(path, "UPDATE secrets SET ciphertext = zeroblob(length(ciphertext)) WHERE id = :id", {"id": str(secret_id)})
    reopened = Vault.open(path, key)
    assert reopened.state is State.OPEN
    with pytest.raises(DamagedSecretError):
        reopened.use(secret_id, user=USER, connection="gmail")


@pytest.mark.parametrize(
    "damage",
    [
        lambda path: path.write_bytes(b"not a database" * 100),
        lambda path: _sql(path, "DELETE FROM meta WHERE name = 'key_check'"),
        lambda path: _sql(path, "UPDATE meta SET value = '2' WHERE name = 'version'"),
        # Not a wrong key: this one still decrypts the secret
        lambda path: _sql(path, "UPDATE meta SET value = zeroblob(length(value)) WHERE name = 'key_check'"),
        lambda path: path.symlink_to(path.rename(path.with_name("moved.db"))),
        lambda path: (path.unlink(), path.mkdir()),
    ],
    ids=["not-sqlite", "no-key-check", "another-version", "damaged-key-check", "symlink", "folder"],
)
def test_a_damaged_vault_is_reported_as_damaged(path: Path, damage: Callable[[Path], object]) -> None:
    key = new_key()
    Vault.open(path, key).store(user=USER, details=details("gmail", Kind.API_KEY), value="key")
    damage(path)

    assert Vault.open(path, key).state is State.DAMAGED
