"""
The brain's files, in the data repository's `brain/` folder. Every function here is blocking.

`area`: another folder of the repository, for the page "How you write" (`jess.commands.writing`).

A path is checked to be a page's (`jess.commands.brain.paths`), then each part of it on the disk: a link is never followed,
whether it is the file, a folder on the way or `brain/` itself, so nothing outside is ever read or written. A file is
replaced whole, and only while it still is what the caller read.
"""

import os
import stat
from collections.abc import Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.paths import SUFFIX, is_page, page_path
from jess.commands.layer import CommandError, ReadAgainError
from jess.data_repo import Area, DataRepo, DataRepoError, blob_id
from jess.db.database import on_failure

# Pages by their path: what each was, and what it becomes. None: no such page
type Changes = Mapping[str, tuple[bytes | None, bytes | None]]


class BrainUnavailableError(CommandError):
    """The brain can't be read or written as it is: nothing changed."""

    status = 503
    code = "brain_unavailable"


def version_of(content: bytes | None) -> str | None:
    """A page's version: the id git gives its content. None: no such page."""
    return None if content is None else blob_id(content)


@dataclass(frozen=True)
class BrainFiles:
    repo: DataRepo
    area: Area = Area.BRAIN

    @property
    def folder(self) -> Path:
        return self.repo.root / self.area.folder

    def checked(self, path: str) -> str:
        """The path, once it is one these files may have. Another kind of file says its own (`jess.commands.library`)."""
        return page_path(path)

    def is_one(self, path: str) -> bool:
        return path.endswith(SUFFIX) and is_page(path)

    def _locate(self, path: str) -> Path:
        """Where the page is, or would be. Refused when a link, or anything but folders, is on the way."""
        at = self.folder
        *folders, name = self.checked(path).split("/")
        for folder in ("", *folders):
            at /= folder
            mode = _mode(at)
            if mode is not None and not stat.S_ISDIR(mode):
                msg = f"{at.relative_to(self.repo.root).as_posix()} in the data folder isn't a folder"
                raise BrainUnavailableError(msg)
        at /= name
        mode = _mode(at)
        if mode is not None and not stat.S_ISREG(mode):
            msg = f"{path} isn't a plain file"
            raise BrainUnavailableError(msg)
        return at

    def read(self, path: str) -> bytes | None:
        """None: there is no such page."""
        return _read(self._locate(path))

    def pages(self) -> dict[str, bytes]:
        """Every page by its path, in order. Links and what isn't a page are left out."""
        mode = _mode(self.folder)
        if mode is not None and not stat.S_ISDIR(mode):
            msg = f"{self.area.folder} in the data folder isn't a folder"
            raise BrainUnavailableError(msg)
        found: dict[str, bytes] = {}
        for folder, _, names in os.walk(self.folder):
            for name in names:
                at = Path(folder, name)
                path = at.relative_to(self.folder).as_posix()
                if not self.is_one(path) or not stat.S_ISREG(_mode(at) or 0):
                    continue
                if (content := _read(at)) is not None:
                    found[path] = content
        return dict(sorted(found.items()))

    def write(self, path: str, content: bytes | None, *, was: bytes | None) -> None:
        """Replace the page, or remove it (None), while it is what the caller read. `ReadAgainError` otherwise."""
        at = self._locate(path)
        if _read(at) != was:
            raise ReadAgainError
        if content is None:
            at.unlink(missing_ok=True)
            return
        at.parent.mkdir(parents=True, exist_ok=True)
        # Inside git's own folder, so never committed until it takes its place. Each area has its own lock, so its own
        writing = self.repo.root / ".git" / f"jess.{self.area}"
        writing.parent.mkdir(exist_ok=True)
        writing.write_bytes(content)
        writing.replace(at)

    def change(self, changes: Changes, summary: str) -> None:
        """Write the pages in one commit, or none of them."""
        written: list[str] = []
        try:
            for path, (was, content) in changes.items():
                self.write(path, content, was=was)
                written.append(path)
            self.repo.commit(self.area, summary, within=tuple(changes))
        except BaseException:
            for path in reversed(written):
                was, content = changes[path]
                self.write(path, was, was=content)
            raise


def changing(session: AsyncSession, files: BrainFiles, changes: Changes, summary: str) -> Callable[[], None]:
    """What writes them in one commit, blocking, and takes them back should the session's transaction fail."""

    def take_back() -> None:
        for path, (was, content) in changes.items():
            # Changed since: it is someone else's now
            with suppress(ReadAgainError):
                files.write(path, was, was=content)
        files.repo.commit(files.area, "take back what was not kept", within=tuple(changes))

    def change() -> None:
        files.change(changes, summary)
        # Here, not after the wait: a cancellation meanwhile is raised by it, and the file has changed
        on_failure(session, take_back)

    return change


def _mode(at: Path) -> int | None:
    """What is there, a link itself and never where it leads. None: nothing."""
    try:
        return at.lstat().st_mode
    except FileNotFoundError:
        return None


def _read(at: Path) -> bytes | None:
    try:
        # O_NOFOLLOW: should it become a link since it was looked at
        with os.fdopen(os.open(at, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)), "rb") as f:
            return f.read()
    except FileNotFoundError:
        return None


# What reading or writing the files may raise, beyond a refusal
FILES_FAILED = (DataRepoError, OSError)
