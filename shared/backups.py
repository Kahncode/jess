"""
The local backups' files (tech §2.8), as each part that writes or reads `backups/` needs them.

- `db/`: the database, written by wal-g (`jess_backups`): `last_full_backup` reads when the newest full one ended.
- `vault/` and `data/`: one file a night, written by `secrets` and by `jess`, each with `nightly_file`.
- `data/lfs/`: what the bundles of `data/` only point at, each object of git LFS once, by its SHA-256 (`keep_object`).
"""

import contextlib
import hashlib
import json
import os
import re
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

# The last nightly backups that stay, however old: the older ones are deleted
KEPT = 7
# Where wal-g keeps the full backups. It writes a backup's sentinel last, so one without it is not whole
_FULL_BACKUPS = "basebackups_005"
_SENTINEL = "_backup_stop_sentinel.json"
# Of `data/`, and of whatever holds a copy of it
OBJECTS = "lfs"
# A larger object is kept in parts: S3 takes 5 GB in one request, and the copy to the bucket stops at a file it refuses
PART_BYTES = 4_000_000_000
# An object's file by its hash, and for one in parts, which of how many
OBJECT_FILE = re.compile(r"(?P<sha256>[0-9a-f]{64})(?:\.(?P<part>\d+)-(?P<of>\d+))?")
_CHUNK = 1024 * 1024


class DamagedObjectError(Exception):
    """An object of git LFS whose content isn't what its name says."""


@contextmanager
def nightly_file(folder: Path, name: str, now: datetime) -> Iterator[Path]:
    """
    Give a path to write this night's `name` to: whole, it takes its place in the folder, and only the last 7 stay.

    `vault.db` becomes `vault-2026-12-23.db`, after the day in UTC: a second one in a day replaces the first. When the
    writing fails, what the folder had stays as it was.
    """
    stem, suffix = Path(name).stem, Path(name).suffix
    writing = folder / f".{name}.writing"
    writing.unlink(missing_ok=True)
    try:
        yield writing
        _to_disk(writing)
        writing.replace(folder / f"{stem}-{now.astimezone(UTC):%Y-%m-%d}{suffix}")
        _to_disk(folder)
    finally:
        writing.unlink(missing_ok=True)
    nights = sorted(folder.glob(f"{stem}-[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]{suffix}"))
    for old in nights[:-KEPT]:
        old.unlink()


def keep_object(source: Path, folder: Path, sha256: str, part_bytes: int = PART_BYTES) -> None:
    """Copy an object of git LFS to the folder, whole and checked against its hash; nothing when it is there already."""
    if sha256 in kept_objects(folder, only=sha256):
        return
    folder.mkdir(parents=True, exist_ok=True)
    count = max(1, -(-source.stat().st_size // part_bytes))
    names = [sha256] if count == 1 else [f"{sha256}.{number}-{count}" for number in range(1, count + 1)]
    written = {folder / f".{name}.writing": folder / name for name in names}
    digest = hashlib.sha256()
    try:
        with source.open("rb") as given:
            for writing in written:
                with writing.open("wb") as out:
                    left = part_bytes
                    while left and (chunk := given.read(min(left, _CHUNK))):
                        out.write(chunk)
                        digest.update(chunk)
                        left -= len(chunk)
                _to_disk(writing)
        if digest.hexdigest() != sha256:
            raise DamagedObjectError(sha256)
        for writing, path in written.items():
            writing.replace(path)
        _to_disk(folder)
    finally:
        for writing in written:
            writing.unlink(missing_ok=True)


def kept_objects(folder: Path, only: str = "") -> dict[str, list[Path]]:
    """Each object of git LFS in the folder, by its hash, with its file or its parts in order. One short of a part is none."""
    names = [path.name for path in folder.glob(f"{only}*") if path.is_file()] if folder.is_dir() else []
    return {sha256: [folder / name for name in files] for sha256, files in whole_objects(names).items()}


def whole_objects(names: Iterable[str]) -> dict[str, list[str]]:
    """Of these names of files, those that make a whole object of git LFS, by its hash, the parts in order."""
    parts: dict[tuple[str, int], dict[int, str]] = {}
    for name in names:
        if found := OBJECT_FILE.fullmatch(name):
            of, part = int(found["of"] or 1), int(found["part"] or 1)
            parts.setdefault((found["sha256"], of), {})[part] = name
    return {
        sha256: [files[part] for part in range(1, of + 1)]
        for (sha256, of), files in parts.items()
        if files.keys() == set(range(1, of + 1))
    }


def _to_disk(path: Path) -> None:
    if os.name == "nt" and path.is_dir():  # Windows opens no folder
        return
    fd = os.open(path, os.O_RDWR if path.is_file() else os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def full_backups(folder: Path) -> dict[str, datetime]:
    """When each full backup of the database ended, by its name; empty when the folder can't be read."""
    ended: dict[str, datetime] = {}
    for ending in (folder / _FULL_BACKUPS).glob(f"*{_SENTINEL}"):
        # One deleted meanwhile, or not wal-g's: not a backup to count on
        if (at := finished_at(ending)) is not None:
            ended[ending.name.removesuffix(_SENTINEL)] = at
    return ended


def last_full_backup(folder: Path) -> datetime | None:
    """When the newest full backup of the database ended; None when there is none, or the folder can't be read."""
    return max(full_backups(folder).values(), default=None)


def finished_at(ending: Path) -> datetime | None:
    with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
        return datetime.fromisoformat(json.loads(ending.read_text(encoding="utf-8"))["FinishTime"])
    return None


def is_full_backup(path: str) -> bool:
    """Whether this path in `backups/` is the last file of a full backup of the database."""
    return path.startswith(f"db/{_FULL_BACKUPS}/") and path.endswith(_SENTINEL)
