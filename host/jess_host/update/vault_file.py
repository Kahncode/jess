"""
The vault's file in a snapshot, and its way back in a rollback: still encrypted, never with its master key (tech §1.10).

`secrets` runs while the snapshot is taken, and may write down a use: SQLite's backup copies one moment of the file. A
rollback puts it back while the stack is stopped.
"""

import contextlib
import os
import shutil
import sqlite3
import stat
from pathlib import Path

from jess_host.update.ports import UpdateError

VAULT = Path("vault") / "vault.db"
_MODE = 0o600
_TIMEOUT_SECONDS = 30


def copy(root: Path, folder: Path) -> None:
    """Copy the vault to `folder`, a new one. Without a vault yet, the folder stays empty."""
    source, target = root / VAULT, folder / VAULT.name
    folder.mkdir(mode=0o700)
    if not _is_there(source):
        return
    os.close(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, _MODE))
    try:
        _back_up(source, target)
    except sqlite3.OperationalError as error:
        msg = f"the vault can't be copied: {error}"
        raise UpdateError(msg) from error
    except sqlite3.DatabaseError:
        # A damaged vault: Jess runs without it, and nothing writes it. An update must still be possible, so as it is
        shutil.copyfile(source, target)


def _back_up(source: Path, target: Path) -> None:
    with (
        contextlib.closing(sqlite3.connect(f"{source.absolute().as_uri()}?mode=ro", uri=True, timeout=_TIMEOUT_SECONDS))
        as vault,
        contextlib.closing(sqlite3.connect(target)) as snapshot,
    ):  # fmt: skip
        vault.backup(snapshot)


def restore(root: Path, folder: Path) -> None:
    """Replace the vault with the snapshot's, in one step, as its folder's owner has it. The stack is stopped."""
    source, target = folder / VAULT.name, root / VAULT
    if not source.is_file():
        return  # there was no vault then: one made since holds nothing Jess used
    incoming = target.with_name(".vault.restoring")
    incoming.unlink(missing_ok=True)
    fd = os.open(incoming, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, _MODE)
    with os.fdopen(fd, "wb") as file, source.open("rb") as snapshot:
        shutil.copyfileobj(snapshot, file)
        owner = target.parent.stat()
        os.fchown(file.fileno(), owner.st_uid, owner.st_gid)
        file.flush()
        os.fsync(file.fileno())
    # Of a write cut short in the file that goes: SQLite would replay it into the one that comes
    target.with_name(f"{target.name}-journal").unlink(missing_ok=True)
    incoming.replace(target)


def _is_there(path: Path) -> bool:
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    if not stat.S_ISREG(info.st_mode):
        # Root follows no link out of a folder that a container writes
        msg = f"{path} isn't a regular file"
        raise UpdateError(msg)
    return True
