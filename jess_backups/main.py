"""
`python -m jess backups [run | now | install-wal-g]`: the commands of the `backups` container.

- `run` (the default): the nightly full backup, and one at once when last night's is missing. First, Jess's right to
  save the database's last changes before a copy.
- `now`: one full backup now, such as before a change by hand. Exits 1 when it fails.
- `install-wal-g`: the one-shot step before PostgreSQL starts: wal-g copied from the image to the volume PostgreSQL's
  container mounts, so its official image runs it as it is.
"""

import shutil
import signal
import sys

from jess_backups.nightly import WalGError, back_up, run_nightly
from jess_backups.settings import BackupsSettings
from shared.core.logging import configure_logging, get_logger


def main(command: str) -> int:
    settings = BackupsSettings.load()
    configure_logging(settings)
    if command == "install-wal-g":
        install_wal_g(settings)
        return 0
    # The container's first process ignores a stop signal it has no handler for. Leaving also ends a running wal-g
    signal.signal(signal.SIGTERM, lambda _signal, _frame: sys.exit(0))
    if command == "run":
        run_nightly(settings)
    try:
        back_up(settings)
    except (WalGError, OSError) as error:
        get_logger().error("The database's full backup failed", problem=str(error))
        return 1
    return 0


def install_wal_g(settings: BackupsSettings) -> None:
    """Replaced in one step: PostgreSQL may be running the one before."""
    target = settings.wal_g.shared_program
    writing = target.with_name(f".{target.name}.writing")
    shutil.copyfile(settings.wal_g.program, writing)
    writing.chmod(0o755)
    writing.replace(target)
