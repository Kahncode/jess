"""
The copy of config/ in a snapshot, and its way back in a rollback, both without the vault's master key (tech §1.10).

No snapshot holds the key, so the file in config/vault-key/ may be the only one on the server: a rollback moves that
folder, never copies or deletes it.
"""

import os
import shutil
from collections.abc import Callable
from pathlib import Path

from jess_host.install import layout

KEY_FOLDER = Path(layout.VAULT_KEY_FOLDER).name


def copy(root: Path, folder: Path, command: Callable[..., str]) -> None:
    """Copy config/ to `folder`, a new one, with its owners and modes: the secrets stay root's."""
    config = root / "config"
    folder.mkdir(mode=0o700)
    entries = sorted(str(path) for path in config.iterdir() if path.name != KEY_FOLDER)
    command("cp", "-a", *entries, str(folder))
    info = config.stat()
    os.chown(folder, info.st_uid, info.st_gid)
    shutil.copystat(config, folder)


def restore(root: Path, folder: Path, command: Callable[..., str]) -> None:
    """
    Replace config/ with the snapshot's, by renames: an interruption leaves one of the two, never a mix.

    The key's folder leaves config/ with the replaced one, and is moved back before that one is deleted. After an
    interruption in between, the next run first moves it back.
    """
    config, incoming, outgoing = (root / name for name in ("config", ".config.restoring", ".config.replaced"))
    _move_key_back(outgoing, config)
    shutil.rmtree(incoming, ignore_errors=True)
    command("cp", "-a", str(folder), str(incoming))
    shutil.rmtree(outgoing, ignore_errors=True)
    if config.exists():
        config.rename(outgoing)
    incoming.rename(config)
    _move_key_back(outgoing, config)
    shutil.rmtree(outgoing, ignore_errors=True)


def _move_key_back(outgoing: Path, config: Path) -> None:
    kept, key_folder = outgoing / KEY_FOLDER, config / KEY_FOLDER
    # The repair of the folders may have made an empty one meanwhile, which the rename replaces
    if not kept.is_dir() or (key_folder.is_dir() and any(key_folder.iterdir())):
        return
    config.mkdir(mode=0o750, exist_ok=True)
    kept.rename(key_folder)
