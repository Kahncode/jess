"""
The packages installed for the library, one file for each lock, in Jess's folder of working files. Blocking.

A run is sent a copy, and nothing it does to that comes back: what was installed never changes. No backup has them, as
they are installed again from the lock.
"""

import hashlib
import os
import time
import uuid
from datetime import timedelta
from pathlib import Path

from jess.commands.workspaces.folder import root
from jess.library.tree import LOCK, PROJECT, Tree
from jess.sandbox.files import pack, unpack

FOLDER = "library-packages"
UNUSED = timedelta(days=14)
# As much as a run may hold (jess_sandbox/asked.py)
MOST_BYTES = 512 * 1024 * 1024


def _place(tree: Tree) -> Path:
    whole = hashlib.sha256(hashlib.sha256(tree[PROJECT]).digest() + hashlib.sha256(tree[LOCK]).digest())
    return root() / FOLDER / f"{whole.hexdigest()}.tar"


def kept(tree: Tree) -> dict[str, bytes] | None:
    """None: they aren't installed."""
    at = _place(tree)
    try:
        packed = at.read_bytes()
        os.utime(at)
    except FileNotFoundError:
        return None
    return unpack(packed, MOST_BYTES)[0]


def keep(tree: Tree, files: dict[str, bytes]) -> None:
    at = _place(tree)
    at.parent.mkdir(parents=True, exist_ok=True)
    part = at.with_name(f".{uuid.uuid4().hex}.part")
    try:
        part.write_bytes(pack(files))
        part.chmod(0o444)
        part.replace(at)
    finally:
        part.unlink(missing_ok=True)


def drop_unused() -> None:
    """Those no run used for a while, and what a failure left half-written."""
    if not (folder := root() / FOLDER).is_dir():
        return
    before = time.time() - UNUSED.total_seconds()
    for each in folder.iterdir():
        if each.stat().st_mtime < before:
            each.unlink(missing_ok=True)
