"""The nightly full backup of the database, and the old ones deleted: wal-g's commands, and when they run."""

import subprocess
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from jess_backups.closing import let_jess_close
from jess_backups.settings import BackupsSettings
from shared.backups import KEPT, last_full_backup
from shared.core.logging import get_logger

# Between two looks at the clock, and after a failure
CHECK_SECONDS = 60
RETRY_SECONDS = 300
# Where wal-g reserves a backup's name: files it closes to the group, whatever the umask
_RESERVATIONS = "backup_reservations"


class WalGError(RuntimeError):
    pass


def is_due(now: datetime, last: datetime | None, hour: int) -> bool:
    """Whether no full backup ended since the last time it was that hour: one missed while off is made at the start."""
    tonight = now.replace(hour=hour, minute=0, second=0, microsecond=0)
    if tonight > now:
        tonight -= timedelta(days=1)
    return last is None or last < tonight


def back_up(settings: BackupsSettings) -> None:
    """A full backup now, then only the last 7 stay, with the changes since the oldest of them."""
    folder = settings.nightly.folder
    program = settings.wal_g.program
    _run(program, "backup-push", str(settings.nightly.postgres_data))
    # By the time each backup says it was made: a copied folder has other file times. The last 7 nights stay, and all of
    # the last 7 days: going back to a time makes one more
    week = f"{datetime.now(UTC) - timedelta(days=KEPT):%Y-%m-%dT%H:%M:%SZ}"
    _run(program, "delete", "retain", "FULL", str(KEPT), "--after", week, "--use-sentinel-time", "--confirm")
    # The off-site copy reads every file through the group (tech §1.14)
    for path in (folder / _RESERVATIONS).rglob("*.json"):
        path.chmod(0o640)


def _run(program: Path, *args: str) -> None:
    done = subprocess.run([program, *args], capture_output=True, encoding="utf-8", errors="replace", check=False)  # noqa: S603 - our own arguments
    if done.returncode != 0:
        lines = done.stderr.strip().splitlines() or ["no message"]
        msg = f"wal-g {args[0]} failed: {lines[-1]}"
        raise WalGError(msg)


def run_nightly(settings: BackupsSettings) -> None:
    """
    Back up every night, until stopped, and first let Jess close PostgreSQL's file of changes.

    A failure is logged and tried again: Jess says so when it lasts.
    """
    may_close = False
    while True:
        may_close = may_close or let_jess_close()
        time.sleep(_look(settings))


def _look(settings: BackupsSettings) -> float:
    """Back up if it is time. Return how long to wait before looking again."""
    log, nightly = get_logger(), settings.nightly
    if not is_due(datetime.now(UTC), last_full_backup(nightly.folder), nightly.hour):
        return CHECK_SECONDS
    try:
        back_up(settings)
    except (WalGError, OSError) as error:
        log.error("The database's full backup failed", problem=str(error))  # noqa: TRY400 - no traceback needed
        return RETRY_SECONDS
    log.info("Made the database's full backup", kept=KEPT)
    return CHECK_SECONDS
