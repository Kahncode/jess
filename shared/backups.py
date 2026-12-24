"""
The local backups' files (tech §2.8), as each part that writes or reads `backups/` needs them.

- `db/`: the database, written by wal-g (`jess_backups`): `last_full_backup` reads when the newest full one ended.
- `vault/` and `data/`: one file a night, written by `secrets` and by `jess`, each with `nightly_file`.
"""

import contextlib
import json
import os
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

# The last nightly backups that stay, however old: the older ones are deleted
KEPT = 7
# Where wal-g keeps the full backups. It writes a backup's sentinel last, so one without it is not whole
_FULL_BACKUPS = "basebackups_005"
_SENTINEL = "_backup_stop_sentinel.json"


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
