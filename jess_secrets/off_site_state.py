"""
What the off-site copy already put in the bucket: a small SQLite file beside the vault (tech §2.8).

It holds nothing secret and nothing only it knows. Without it, or with another bucket, the next copy looks for each file
in the bucket first (`jess_secrets.off_site`), so nothing there is sent twice.
"""

import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from shared.secrets_contract import CopyProblem

_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS copy (
        only INTEGER PRIMARY KEY CHECK (only = 1),
        bucket TEXT NOT NULL,
        size INTEGER,
        copied_at TEXT,
        problem TEXT,
        detail TEXT,
        since TEXT
    )""",
    # The local files as they were when they reached the bucket
    "CREATE TABLE IF NOT EXISTS files (path TEXT PRIMARY KEY, size INTEGER NOT NULL, changed INTEGER NOT NULL)",
)


@dataclass(frozen=True)
class Progress:
    # What Jess put in the bucket, None until the first copy looked
    size: int | None = None
    copied_at: datetime | None = None
    problem: CopyProblem | None = None
    detail: str | None = None
    # The oldest moment the bucket can bring back
    since: datetime | None = None


class State:
    """`bucket`: which one it is about, its address and its name. What it says of another is forgotten by `start`."""

    def __init__(self, path: Path, bucket: str) -> None:
        self._path = path
        self._bucket = bucket

    def start(self) -> dict[str, tuple[int, int]]:
        """Each file already there, by its path: its size and when it had changed. A damaged state starts again."""
        try:
            return self._start()
        except sqlite3.DatabaseError:
            self._path.unlink(missing_ok=True)
            return self._start()

    def _start(self) -> dict[str, tuple[int, int]]:
        with self._open() as db:
            if db.execute("SELECT 1 FROM copy WHERE bucket = ?", (self._bucket,)).fetchone() is None:
                db.execute("DELETE FROM files")
                db.execute("INSERT OR REPLACE INTO copy (only, bucket) VALUES (1, ?)", (self._bucket,))
            return {path: (size, changed) for path, size, changed in db.execute("SELECT * FROM files")}

    def read(self) -> Progress:
        if not self._path.exists():
            return Progress()
        try:
            with self._open() as db:
                query = "SELECT size, copied_at, problem, detail, since FROM copy WHERE bucket = ?"
                found = db.execute(query, (self._bucket,)).fetchone()
        except sqlite3.DatabaseError:
            return Progress()
        if found is None:
            return Progress()
        size, copied_at, problem, detail, since = found
        stopped = CopyProblem(problem) if problem else None
        return Progress(size, _moment(copied_at), stopped, detail, _moment(since))

    def found(self, size: int, since: datetime | None) -> None:
        """What the bucket held before this server's first copy."""
        with self._open() as db:
            db.execute("UPDATE copy SET size = ?, since = ?", (size, since.isoformat() if since else None))

    def reaches(self, moment: datetime) -> None:
        """A full backup that ended then is there: the first one says how far back the bucket goes."""
        with self._open() as db:
            db.execute("UPDATE copy SET since = coalesce(since, ?)", (moment.isoformat(),))

    def freed(self, size: int, since: datetime | None) -> None:
        """A cleanup deleted this much there. `since`: how far back it goes now, None when that didn't change."""
        with self._open() as db:
            values = (size, since.isoformat() if since else None)
            db.execute("UPDATE copy SET size = max(size - ?, 0), since = coalesce(?, since)", values)

    def add(self, path: str, size: int, changed: int, *, sent: bool) -> None:
        """The file is there: what stopped the last copy is over."""
        with self._open() as db:
            db.execute("UPDATE copy SET problem = NULL, detail = NULL")
            db.execute("INSERT OR REPLACE INTO files VALUES (?, ?, ?)", (path, size, changed))
            if sent:
                db.execute("UPDATE copy SET size = size + ?", (size,))

    def forget(self, paths: set[str]) -> None:
        """Files deleted on this server: they stay in the bucket."""
        with self._open() as db:
            db.executemany("DELETE FROM files WHERE path = ?", [(path,) for path in paths])

    def done(self, at: datetime) -> None:
        with self._open() as db:
            db.execute("UPDATE copy SET copied_at = ?, problem = NULL, detail = NULL", (at.isoformat(),))

    def failed(self, problem: CopyProblem, detail: str) -> None:
        with self._open() as db:
            db.execute("UPDATE copy SET problem = ?, detail = ?", (problem, detail))

    @contextmanager
    def _open(self) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(self._path, timeout=5)) as db, db:
            for statement in _SCHEMA:
                db.execute(statement)
            yield db


def _moment(text: str | None) -> datetime | None:
    return datetime.fromisoformat(text) if text else None
