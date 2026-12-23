"""
A new vault in the place of one that can't be opened (tech §2.8, level 4): `jess new-vault`, on the host.

Only ever asked for: `secrets` never starts one by itself, so a key found again still opens the old vault. Nothing is
deleted: the old vault and its key file are renamed beside the new ones, with the time in their names, and putting them
back undoes it. The new vault gets a new key: the old one opened nothing here, or is still the old vault's.

Each step is a rename or a new file, in an order that leaves a vault that opens whenever it is cut short: with the old
vault aside, the next start makes an empty one with the key there is, or a new key when there is none (`create-key`).
"""

import os
from datetime import UTC, datetime
from pathlib import Path

from jess_secrets.crypto import new_key
from jess_secrets.errors import State, VaultClosedError, VaultError
from jess_secrets.key_file import read_key, write_key
from jess_secrets.store import vault_lock
from jess_secrets.vault import Vault

# SQLite's own file beside the vault, left by a crash: it belongs to the old one, and would be applied to the new
_JOURNAL = "-journal"


class VaultOpensError(VaultError):
    """The vault opens: what it holds is never set aside."""


def start_again(vault_file: Path, key_file: Path) -> None:
    """Raises BlockingIOError while `secrets` runs, and VaultOpensError when the vault opens."""
    with vault_lock(vault_file, alone=True):
        if Vault.open(vault_file, read_key(key_file)).state is State.OPEN:
            raise VaultOpensError
        suffix = f".{datetime.now(UTC):%Y%m%dT%H%M%S%fZ}"
        old = vault_file.with_name(vault_file.name + suffix)
        _set_aside(vault_file, old)
        _set_aside(vault_file.with_name(vault_file.name + _JOURNAL), old.with_name(old.name + _JOURNAL))
        _set_aside(key_file, key_file.with_name(key_file.name + suffix))
        key = new_key()
        write_key(key_file, key)
        vault = Vault.open(vault_file, key)
        if vault.state is not State.OPEN:
            raise VaultClosedError(vault.state)


def _set_aside(path: Path, to: Path) -> None:
    # A key that is missing has nothing to keep; a symlink is moved as it is
    if os.path.lexists(path):
        path.rename(to)
