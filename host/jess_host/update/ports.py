"""
What the updater reads from and does to the instance. `system.SystemInstance` is the real one; tests use a fake.

The decisions (the order of the steps, what counts as healthy, what to keep) are in the other modules, which call
only this, so each step and each failure is tested without Docker or root (tech §1.11).
"""

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Protocol


class UpdateError(Exception):
    """A step failed. The message says why, for the status file and the journal: never a secret."""


class Pause(StrEnum):
    """The update pause, as the admin API reports it (jess/db/pause.py)."""

    NONE = "none"
    DRAINING = "draining"
    READ_ONLY = "read_only"


class Mode(StrEnum):
    """How a new release installs, as Jess's settings say (tech §1.10): by itself, or after a yes on its card."""

    AUTO = "auto"
    ASK = "ask"


class Answer(StrEnum):
    """The answer to a version offered in ask mode. No answer yet: it waits."""

    INSTALL = "install"
    SKIP = "skip"


@dataclass(frozen=True)
class PauseStatus:
    pause: Pause
    running_jobs: int


@dataclass(frozen=True)
class Release:
    version: str
    image: str  # repository@sha256:…, as config/.env names it

    @property
    def repository(self) -> str:
        return self.image.partition("@")[0]


@dataclass(frozen=True)
class Checked:
    """A result of the self-check: its status, and what it found, never a secret."""

    status: str
    message: str
    made: bool = True  # False: the check couldn't be made, a failure all the same


@dataclass(frozen=True)
class Health:
    """What the running release answers. None where it doesn't answer."""

    version: str | None  # GET /health
    ready: bool  # GET /ready: the database answers and the worker ticked recently
    seconds_since_tick: float | None


@dataclass(frozen=True)
class LocalImage:
    """An image of Jess's repository on this server: its digest, and the references Docker knows it by."""

    digest: str
    references: tuple[str, ...]


@dataclass(frozen=True)
class Disk:
    snapshot_free: int  # free bytes where snapshots go
    docker_free: int  # free bytes where Docker keeps images
    database_size: int  # bytes of db/, which the dump roughly needs


class Instance(Protocol):
    """Each method raises UpdateError when it fails, saying why."""

    @property
    def root(self) -> Path:
        """The instance's folder, /srv/jess on a server."""
        ...

    # The releases
    def current(self) -> Release: ...

    def tags(self, repository: str) -> list[str]: ...

    def pull(self, repository: str, version: str) -> Release: ...

    def verify(self, target: Release) -> None:
        """Return only if the image is signed by the release workflow (D41)."""
        ...

    def stage(self, target: Release) -> None:
        """
        Copy the Compose file out of the verified image, and install its host tools in their own folder.

        The brain's and the sandbox's images, which that file names by digest, are verified and pulled too.
        """
        ...

    def disk(self) -> Disk: ...

    def notes(self, target: Release) -> str:
        """The release notes the verified image carries, as Markdown."""
        ...

    # The instance's folders and its self-check
    def repair_folders(self) -> list[str]:
        """Fix the owner, group and mode of the instance's folders, and load the sandbox's profile; say what was fixed."""
        ...

    def apply_layout(self, version: str) -> list[str]:
        """
        Create the folders and secrets this release's layout needs, with its own host tools; say what changed.

        Safe to run again. An existing secret keeps its value, and what is inside the folders is never touched.
        """
        ...

    def doctor(self, version: str) -> dict[str, Checked]:
        """`jess doctor --security` of these host tools: each result, by its id."""
        ...

    # The pause, through the admin API
    def pause_status(self) -> PauseStatus: ...

    def drain(self) -> None: ...

    def interrupt(self) -> int: ...

    def read_only(self) -> None: ...

    def resume(self) -> None: ...

    # Updates that ask first, and the results, through the admin API
    def update_mode(self) -> Mode: ...

    def offer(self, target: Release, running: str, notes: str) -> None:
        """Offer this verified release, by its exact image: Jess asks about it on a card."""
        ...

    def answer(self, target: Release) -> Answer | None:
        """The answer to the offer of this release, by its exact image; None while it waits."""
        ...

    def report(self, result: dict[str, str | None]) -> None:
        """Tell Jess what an update did: recorded once by its id, in Activity and the history."""
        ...

    def report_self_check(self, result: dict[str, object]) -> None:
        """Tell Jess what fails in the self-check, or that nothing does: one card for as long as it lasts."""
        ...

    # The snapshot
    def dump_database(self, path: Path) -> None: ...

    def check_dump(self, path: Path) -> None:
        """Raise unless the dump can be read back."""
        ...

    def copy_config(self, folder: Path) -> None: ...

    def copy_vault(self, folder: Path) -> None:
        """The vault's file, still encrypted, as it is at one moment. Never its master key."""
        ...

    # The stack
    def install_release(self, target: Release) -> None:
        """Write the staged Compose file into config/, and the release's image into config/.env."""
        ...

    def restore_config(self, folder: Path) -> None: ...

    def restore_vault(self, folder: Path) -> None:
        """Put the snapshot's vault back. The stack is stopped."""
        ...

    def start(self) -> None:
        """Start the stack and wait until its containers are healthy; raise if they aren't."""
        ...

    def start_database(self) -> None: ...

    def restore_database(self, path: Path) -> None:
        """Replace the database with the dump. The stack is stopped except PostgreSQL."""
        ...

    def stop(self) -> None: ...

    def health(self) -> Health: ...

    def link_tools(self, version: str) -> None: ...

    # Cleanup
    def images(self, repository: str) -> list[LocalImage]: ...

    def unused_part_images(self, kept: list[Release]) -> list[str]:
        """The references of the brain's and the sandbox's images that none of these releases names."""
        ...

    def remove_image(self, reference: str) -> None: ...

    def tool_versions(self) -> list[str]: ...

    def remove_tools(self, version: str) -> None: ...

    def remove_staged(self, version: str) -> None: ...

    def remove_snapshot(self, name: str) -> None: ...

    # Time and the journal
    def now(self) -> float: ...

    def sleep(self, seconds: float) -> None: ...

    def journal(self, message: str, *, error: bool = False) -> None: ...
