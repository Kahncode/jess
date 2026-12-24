"""
A new master key for the vault (tech §6.1): `jess rotate-key`, on the host.

The key file and the vault can't change in one write, so the change of the key file is the one that counts:

1. Every value is encrypted again with the new key, beside the ones in use, in one transaction of the vault. The old key
   still opens everything.
2. The new key file takes the old one's place, by a rename: from then on, the new key is the vault's.
3. Opening the vault with the new key puts its ciphertexts in use, and makes a new version of the recovery kit.

Stopped anywhere, the key file on disk is the one that opens the vault: before the rename the old one, whose next
opening drops what was prepared; after it the new one, whose next opening finishes. Nothing else may hold the vault
meanwhile (`vault_lock`).
"""

from pathlib import Path

from jess_secrets.crypto import new_key, seal
from jess_secrets.errors import State, VaultClosedError
from jess_secrets.key_check import prepare_key_check
from jess_secrets.key_file import read_key, replace_key
from jess_secrets.store import all_rows, transaction, vault_lock
from jess_secrets.vault import Vault


def rotate(vault_file: Path, key_file: Path) -> None:
    """Raises BlockingIOError while `secrets` runs, and DamagedSecretError for a value the old key doesn't open."""
    with vault_lock(vault_file, alone=True):
        key = _opened(vault_file, key_file)
        new = new_key()
        _prepare(vault_file, key, new)
        replace_key(key_file, new)
        _opened(vault_file, key_file)


def _opened(vault_file: Path, key_file: Path) -> bytes:
    key = read_key(key_file)
    vault = Vault.open(vault_file, key)
    if key is None or vault.state is not State.OPEN:
        raise VaultClosedError(vault.state)
    return key


def _prepare(vault_file: Path, key: bytes, new: bytes) -> None:
    with transaction(vault_file) as db:
        for row in all_rows(db):
            nonce, ciphertext = seal(new, row.unsealed(key).content(), row.associated())
            db.execute("INSERT INTO rotation VALUES (?, ?, ?)", (str(row.id), nonce, ciphertext))
        prepare_key_check(db, new)
