"""
What you asked for in Settings, as `secrets` writes it in its own folder: the home route on, or off (tech §5.5).

Read as something a container wrote: never through a link, bounded, and each part checked. It works once.
"""

import json
import os
import shutil
from pathlib import Path

from jess_host.update.ports import UpdateError

FILE = Path("vault") / "home-route.json"
FORMAT = 1
_MAX_BYTES = 1024


def take(root: Path) -> bool | None:
    """On or off, None when nothing was asked; raise UpdateError for what can't be read. The file goes, whatever comes."""
    try:
        return _read(root / FILE)
    finally:
        discard(root)


def discard(root: Path) -> None:
    path = root / FILE
    try:
        # A folder in its place would start the unit again and again
        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        else:
            path.unlink(missing_ok=True)
    except OSError as error:
        msg = f"{path} can't be deleted: {error.strerror}"
        raise UpdateError(msg) from error


def _read(path: Path) -> bool | None:
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except FileNotFoundError:
        return None
    except OSError as error:
        msg = f"{path} can't be read: {error.strerror}"
        raise UpdateError(msg) from error
    try:
        with os.fdopen(fd, "rb") as file:
            return _parsed(json.loads(file.read(_MAX_BYTES)))
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as error:
        msg = f"{path} doesn't say on or off: {type(error).__name__}"
        raise UpdateError(msg) from error


def _parsed(asked: dict) -> bool:
    # Neither 1 nor "false" is an answer
    if asked["format"] != FORMAT or not isinstance(asked["on"], bool):
        msg = "another format"
        raise ValueError(msg)
    return asked["on"]
