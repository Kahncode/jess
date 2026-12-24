"""What going back does to the server beyond what the updater does (`update.ports`). Tests use a fake."""

from pathlib import Path
from typing import Protocol


class Backups(Protocol):
    """Each method raises UpdateError when it fails, saying why. Each is safe to run again."""

    def save_changes(self) -> None:
        """Have PostgreSQL save its changes up to now among the backups, and wait until they are."""
        ...

    def full_backups(self) -> dict[str, float]:
        """When each full backup on this server ended, by its name."""
        ...

    def fetch_older(self, at: str, to: Path) -> str:
        """Bring back from the bucket what a moment needs. The name of the full backup it starts from."""
        ...

    def restore(self, backup: str, at: str | None, into: Path, older: Path | None) -> None:
        """The database as it was at that moment, or at the last change there is, in a new folder. The stack may run."""
        ...

    def dump_kept(self, path: Path) -> None:
        """What stays as it is now: the passkeys, the sessions and the secret inventory, as SQL."""
        ...

    def load_kept(self, path: Path) -> None:
        """Bring the database that took the place of the one in use up to the running release, then put those in it."""
        ...

    def save_files(self) -> str:
        """Commit what is not in the data repository yet. The commit."""
        ...

    def files_back_to(self, at: str) -> None: ...

    def files_return_to(self, commit: str) -> None: ...

    def move(self, path: Path, to: Path) -> None:
        """Rename a folder, on the same file system."""
        ...

    def remove(self, folder: Path) -> None: ...

    def full_backup(self) -> None:
        """A full backup of the database in use, now: going back again to a moment after this one starts from it."""
        ...

    def report(self, result: dict[str, str | None]) -> None: ...
