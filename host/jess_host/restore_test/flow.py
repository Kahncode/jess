"""
The monthly restore test, in order (tech §2.8, D64).

1. What a test cut short left is removed.
2. The newest backups are fetched from the bucket, where the vault's snapshot must open with this server's key, and
   every large file that the data folder's bundle points at must be found whole.
3. The database is restored in a container of its own, without a network, down to the last change there is.
4. The files you added that it names must be in the bucket, each found whole when the backups were fetched. One added
   in the last day may not be there yet.
5. Its rows are counted, and compared with the database in use, which has changed since: a table misses rows when it has
   fewer than the ones nothing has written since the backup.
6. All of it is removed, whatever came of it, and Jess is told.

It changes nothing of Jess's, which runs all along. When it can't be made now, such as while Jess doesn't answer, that
says nothing of the backups: it isn't a failure, and systemd tries again an hour later.
"""

import uuid
from dataclasses import dataclass
from typing import Protocol

from jess_host.restore_test.state import Store
from jess_host.update.database import MARKER
from jess_host.update.ports import UpdateError
from jess_host.update.state import timestamp

# Exit codes: systemd tries again after any but the first two (`unit`)
PASSED, FAILED, NOT_NOW = 0, 1, 75
_TABLES_NAMED = 5


class NotNowError(Exception):
    """The test can't be made now, whatever the backups are worth."""


@dataclass(frozen=True)
class Fetched:
    """The full backup to start from, and the files that the bucket has whole, by their hash."""

    backup: str
    # Those you added
    sources: frozenset[str]
    # The large ones of the data folder, and those that the newest bundle of it points at
    objects: frozenset[str] = frozenset()
    named: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Restored:
    """The database of the backup: the first transaction it knows nothing of, each table's rows, and your files."""

    backup: str
    next_transaction: int
    rows: dict[str, int]
    # Those you added over a day ago, by their hash
    sources: frozenset[str] = frozenset()


class Server(Protocol):
    """Each method raises `UpdateError`, saying why, never with a secret."""

    def why_not_now(self) -> str | None:
        """Why no test can be made now; None when one can."""
        ...

    def lacks_space(self) -> bool: ...

    def fetch(self) -> Fetched | None:
        """Bring back the newest backups. None: there is no bucket."""
        ...

    def restore(self, backup: str) -> Restored: ...

    def unchanged_rows(self, restored: Restored) -> dict[str, int]:
        """Each table's rows, in the database in use, that nothing wrote since the backup: it must have them all."""
        ...

    def clear(self) -> None:
        """Remove every container and file of a test. Nothing when there are none."""
        ...

    def report(self, result: dict[str, str | None]) -> None: ...

    def now(self) -> float: ...

    def journal(self, message: str, *, error: bool = False) -> None: ...


def run_test(server: Server, store: Store) -> int:
    try:
        code = _cleared(server, store)
    except NotNowError as error:
        server.journal(f"The restore test can't be made now: {error}", error=True)
        code = NOT_NOW
    send(server, store)
    return code


def _cleared(server: Server, store: Store) -> int:
    """Clear before and after. The result is saved only once nothing is left: a test that can't clean up has failed."""
    reason: str | None = None
    try:
        server.clear()
        try:
            if not _test(server):
                server.journal("Nothing to test: no bucket is set up")
                return PASSED
        finally:
            server.clear()
    except UpdateError as error:
        reason = str(error) or "it gave no reason"
    store.add(
        {
            "id": str(uuid.uuid4()),
            "outcome": "failed" if reason else "passed",
            "reason": reason[:2000] if reason else None,
            "happened_at": timestamp(server.now()),
        }
    )
    if reason:
        server.journal(f"The restore test failed: {reason}", error=True)
        return FAILED
    server.journal("The bucket's last backup restores: its rows are there, and its vault opens")
    return PASSED


def _test(server: Server) -> bool:
    """False: there is nothing to test. Raise when the backup doesn't hold."""
    if (why := server.why_not_now()) is not None:
        raise NotNowError(why)
    if server.lacks_space():
        msg = "there is too little free disk space to restore the backup beside Jess"
        raise UpdateError(msg)
    server.journal("Fetching the last backup from the bucket")
    fetched = server.fetch()
    if fetched is None:
        return False
    if lost := fetched.named - fetched.objects:
        msg = f"the bucket misses {len(lost)} of the files of your projects"
        raise UpdateError(msg)
    server.journal(f"Restoring {fetched.backup}")
    restored = server.restore(fetched.backup)
    if not restored.rows.get(MARKER):
        msg = "the restored database isn't Jess's: its tables aren't in it"
        raise UpdateError(msg)
    if lost := restored.sources - fetched.sources:
        msg = f"the bucket misses {len(lost)} of the files you added"
        raise UpdateError(msg)
    _check_rows(server, restored)
    return True


def _check_rows(server: Server, restored: Restored) -> None:
    try:
        expected = server.unchanged_rows(restored)
    except UpdateError as error:
        # Of the database in use, not of the backup
        raise NotNowError(str(error)) from error
    missing = [
        f"{table} ({restored.rows.get(table, 0)} of at least {rows})"
        for table, rows in sorted(expected.items())
        if restored.rows.get(table, 0) < rows
    ]
    if missing:
        more = f" and {len(missing) - _TABLES_NAMED} more" if len(missing) > _TABLES_NAMED else ""
        msg = f"the restored database misses rows: {', '.join(missing[:_TABLES_NAMED])}{more}"
        raise UpdateError(msg)


def tidy(server: Server, store: Store) -> None:
    """At each run of the updater: what a test cut short left is removed, and Jess hears of what it missed."""
    try:
        server.clear()
    except UpdateError as error:
        server.journal(f"What a restore test left can't be removed: {error}", error=True)
    send(server, store)


def send(server: Server, store: Store) -> None:
    """Tell Jess each result, oldest first, until it has them all: it records each once, by its id."""
    waiting = store.load()
    while waiting:
        try:
            server.report(waiting[0])
        except UpdateError as error:
            server.journal(f"Jess will be told of the restore test at the updater's next run: {error}")
            return
        waiting = waiting[1:]
        store.save(waiting)
