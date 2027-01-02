"""Which files of the database's backups a full backup is restored with, by wal-g's names for them (tech §2.8)."""

import re
from pathlib import PurePosixPath

_WAL = re.compile(r"db/wal_005/(?P<timeline>[0-9A-F]{8})(?P<segment>[0-9A-F]{16})\b")
_HISTORY = re.compile(r"db/wal_005/[0-9A-F]{8}\.history\.")


def _number(segment: str) -> int:
    """A segment's place in its timeline: 256 of them for each of the first 8 digits."""
    return int(segment[:8], 16) * 256 + int(segment[8:], 16)


def is_needed(path: str, first: dict[str, str], last: int | None) -> bool:
    """The full backup's own files, the changes from its start to `last`, and every timeline's history."""
    if _HISTORY.match(path):
        return True
    if (wal := _WAL.match(path)) is not None:
        number = _number(wal["segment"])
        return wal["timeline"] == first["timeline"] and _number(first["segment"]) <= number <= (last or number)
    parts = PurePosixPath(path).parts
    return (
        parts[:2] == ("db", "basebackups_005") and parts[2].removesuffix("_backup_stop_sentinel.json") == first["name"]
    )
