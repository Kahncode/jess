"""What the installer reads from and does to the server. `system.SystemMachine` is the real one; tests use a fake."""

from collections.abc import Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from jess_host.doctor.facts import Listener, PathInfo

# An owner is a name, resolved when it is applied, or a number
Owner = str | int


class InstallError(Exception):
    """The installation stops here, and says why. Nothing after this point has been changed."""


@dataclass(frozen=True)
class Completed:
    code: int
    stdout: str = ""
    stderr: str = ""


class Machine(Protocol):
    def run(
        self,
        argv: Sequence[str],
        *,
        env: Mapping[str, str] | None = None,
        cwd: Path | None = None,
        interactive: bool = False,
    ) -> Completed:
        """Run a command, without a shell. `interactive` gives it the terminal and captures nothing."""
        ...

    def which(self, name: str) -> str | None: ...

    def read_text(self, path: Path) -> str | None:
        """A file's content, or None if it's missing or unreadable."""
        ...

    def path_info(self, path: Path) -> PathInfo | None: ...

    def readlink(self, path: Path) -> Path | None:
        """Where a symbolic link points, or None if the path isn't one."""
        ...

    def list_files(self, folder: Path) -> list[Path]:
        """The regular files under a folder, at any depth, relative to it."""
        ...

    def ensure_folder(self, path: Path, *, user: Owner, group: Owner, mode: int) -> None: ...

    def write_file(self, path: Path, content: bytes, *, user: Owner, group: Owner, mode: int) -> None:
        """Replace a file atomically, with its owner and mode set before it appears."""
        ...

    def create_secret(self, path: Path, value: str, *, user: Owner, group: Owner, mode: int) -> None:
        """Create the file with `value` only if it doesn't exist; set the owner and mode either way."""
        ...

    def symlink(self, target: Path, path: Path) -> None: ...

    def remove(self, path: Path) -> None: ...

    def download(self, url: str) -> bytes: ...

    def private_folder(self) -> AbstractContextManager[Path]:
        """A new temporary folder only root can enter, deleted on exit."""
        ...

    def user_ids(self, name: str) -> tuple[int, int] | None:
        """A user's UID and primary GID, or None if there's no such user."""
        ...

    def group_id(self, name: str) -> int | None: ...

    def group_members(self, name: str) -> list[str]:
        """The users whose secondary groups include this one."""
        ...

    def disk_usage(self, path: Path) -> tuple[int, int]:
        """Total and free bytes of the file system that holds `path`, or would once created."""
        ...

    def listeners(self) -> list[Listener]: ...

    def architecture(self) -> str:
        """The processor, as `uname -m` names it: x86_64, aarch64."""
        ...

    def kernel(self) -> str:
        """The kernel, as `uname -s` names it: Linux, Darwin."""
        ...

    def effective_uid(self) -> int: ...

    def environ(self, name: str) -> str | None: ...
