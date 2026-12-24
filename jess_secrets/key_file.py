"""
The vault master key: a file of its own in config/, mounted read-only into `secrets` alone (tech §6.1).

It is checked at every start: a regular file and not a symlink (opened with `O_NOFOLLOW`), owned by the user `secrets`
runs as, and readable by nobody else. A file that fails a check stops `secrets` from starting: a key others could read
is a key to assume taken. The key is 32 random bytes, written in base64 on one line, so it can be copied into the
recovery kit and back.
"""

import base64
import binascii
import contextlib
import errno
import os
import stat
from pathlib import Path

from jess_secrets.crypto import KEY_BYTES

# Read, write or enter for the group or others
_SHARED_BITS = 0o077
KEY_MODE = 0o400
_MAX_FILE_BYTES = 1024


class KeyFileError(Exception):
    """The key file fails a check: `secrets` doesn't start. The message names the file, never the key."""


def read_key(path: Path, *, owner: int | None = None) -> bytes | None:
    """The master key, or None when there is no key file. `owner`: the expected UID, by default this process's."""
    expected = os.geteuid() if owner is None else owner
    try:
        # O_NONBLOCK: a FIFO in the key's place fails the check below instead of blocking the start
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    except OSError as error:
        if error.errno == errno.ELOOP:
            msg = f"{path} is a symlink: the key must be a regular file"
            raise KeyFileError(msg) from None
        msg = f"{path} can't be opened: {error.strerror}"
        raise KeyFileError(msg) from None
    with os.fdopen(fd, "rb") as file:
        info = os.fstat(file.fileno())
        _check(path, info, expected)
        content = file.read(_MAX_FILE_BYTES + 1)
    return _decode(path, content)


def _check(path: Path, info: os.stat_result, owner: int) -> None:
    if not stat.S_ISREG(info.st_mode):
        msg = f"{path} isn't a regular file"
        raise KeyFileError(msg)
    if info.st_uid != owner:
        msg = f"{path} belongs to UID {info.st_uid}, not {owner}, the user secrets runs as"
        raise KeyFileError(msg)
    mode = stat.S_IMODE(info.st_mode)
    if mode & _SHARED_BITS:
        msg = f"{path} is open to its group or others (mode {mode:o}): it must be {KEY_MODE:o}"
        raise KeyFileError(msg)


def _decode(path: Path, content: bytes) -> bytes:
    try:
        return key_of(content)
    except KeyFileError:
        msg = f"{path} doesn't hold a vault key: {KEY_BYTES} bytes in base64"
        raise KeyFileError(msg) from None


def key_of(text: bytes) -> bytes:
    """The key as the key file and the recovery kit write it. Raises when it isn't one, without saying what it was."""
    try:
        key = base64.b64decode(text.strip(), validate=True)
    except binascii.Error, ValueError:
        key = b""
    if len(key) != KEY_BYTES:
        msg = f"Not a vault key: {KEY_BYTES} bytes in base64"
        raise KeyFileError(msg)
    return key


def write_key(path: Path, key: bytes) -> None:
    """Write a new key file, readable by its owner alone. Never over an existing file, nor through a symlink."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC, KEY_MODE)
    with os.fdopen(fd, "wb") as file:
        file.write(base64.b64encode(key) + b"\n")
        file.flush()
        os.fsync(file.fileno())
    # The key is lost with a crash only before this: the folder's entry is on disk once it returns
    _sync_folder(path)


def replace_key(path: Path, key: bytes) -> None:
    """Put a new key in the key file's place at once: a crash leaves the old one or the new one, whole."""
    draft = path.with_name(f"{path.name}.new")
    # One left by a crash: it never opened anything
    draft.unlink(missing_ok=True)
    try:
        write_key(draft, key)
        draft.replace(path)
    except BaseException:
        with contextlib.suppress(OSError):
            draft.unlink(missing_ok=True)
        raise
    _sync_folder(path)


def _sync_folder(path: Path) -> None:
    folder = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(folder)
    finally:
        os.close(folder)
