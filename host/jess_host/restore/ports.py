"""What `jess restore` needs from the server beyond the installer. `system.NewServer` is the real one."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


class Found(StrEnum):
    """What is on this server already."""

    NOTHING = "nothing"
    # A restore was cut short: before Jess's own database was in place, or after
    HALF_FETCHED = "half_fetched"
    IN_PLACE = "in_place"
    JESS = "jess"


@dataclass(frozen=True)
class Release:
    """What backups/release.json says of the backups: which release made them, at which address."""

    version: str
    address: str


class Server(Protocol):
    """Each method raises `UpdateError`, saying why. The kit is never in a command, a log or an error."""

    def found(self) -> Found: ...

    def begin(self) -> None:
        """Mark that a restore is under way, and clear what one cut short brought here."""
        ...

    def look(self, kit: str) -> None:
        """Bring back what `release` reads, and nothing else."""
        ...

    def release(self) -> Release:
        """Of the backups being brought back, or that were before this run."""
        ...

    def bring_back(self, kit: str) -> None:
        """The vault with its key, the files, then the database, last: once it is there, all of it is."""
        ...

    def resume(self) -> None:
        """Lift the pause the backup may have been made in."""
        ...

    def full_backup(self) -> None: ...

    def end(self) -> None: ...
