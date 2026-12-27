"""
The files of your sources, each named by its SHA-256 (tech §2.9): the same content is one file, and none ever changes.

`SourceFiles` is `sources/`, which holds a file exactly while a source has it. `Copies` is `backups/sources/`, which the
worker fills: from there a file comes back after going back to a time or a restore. Every method blocks: call it in a
thread.
"""

import hashlib
import os
import re
import time
import uuid
from collections.abc import Collection, Iterator
from contextlib import suppress
from http import HTTPStatus
from pathlib import Path

from jess.commands.layer import CommandError
from jess.settings import get_settings

_NAME = re.compile(r"[0-9a-f]{64}")
_CHUNK = 1024 * 1024
# Longer than an upload takes: a file with no source by then is one whose upload failed, or that Jess went back from
_LEFT_BEHIND_SECONDS = 3600
# Going back to any of the last 7 days, and undoing that for 7 days more, finds the files of then
_KEPT_SECONDS = 15 * 24 * 3600
_UNUSED = ".unused"


class NoSourcesFolderError(CommandError):
    status = HTTPStatus.SERVICE_UNAVAILABLE
    code = "no_sources_folder"

    def __init__(self) -> None:
        super().__init__("I have no folder to keep files in")


class DamagedCopyError(Exception):
    """A copy whose content isn't what its name says."""


def digest_of(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _names(folder: Path) -> Iterator[Path]:
    if folder.is_dir():
        yield from (path for path in folder.iterdir() if _NAME.fullmatch(path.name))


def _to_disk(path: Path, source: Path | bytes) -> None:
    """Whole on the disk, or not there. A copy is checked against its name."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f".{path.name}.{uuid.uuid4().hex}.part")
    digest = hashlib.sha256()
    try:
        with part.open("wb") as out:
            if isinstance(source, bytes):
                out.write(source)
                digest.update(source)
            else:
                with source.open("rb") as given:
                    while chunk := given.read(_CHUNK):
                        out.write(chunk)
                        digest.update(chunk)
            out.flush()
            os.fsync(out.fileno())
        if digest.hexdigest() != path.name:
            raise DamagedCopyError
        part.replace(path)
    finally:
        part.unlink(missing_ok=True)


class SourceFiles:
    def __init__(self, root: Path | None) -> None:
        if root is None:
            raise NoSourcesFolderError
        self._root = root

    @classmethod
    def configured(cls) -> SourceFiles:
        return cls(get_settings().sources.root)

    def path(self, sha256: str) -> Path:
        if not _NAME.fullmatch(sha256):
            msg = "A source's file is named by its SHA-256"
            raise ValueError(msg)
        return self._root / sha256

    def save(self, sha256: str, content: bytes) -> None:
        if not self.path(sha256).is_file():
            _to_disk(self.path(sha256), content)

    def delete(self, sha256: str) -> None:
        self.path(sha256).unlink(missing_ok=True)

    def left_behind(self, used: Collection[str]) -> list[str]:
        """Those no source has, once no upload can still be under way."""
        before = time.time() - _LEFT_BEHIND_SECONDS
        found = []
        for path in _names(self._root):
            with suppress(FileNotFoundError):
                if path.name not in used and path.stat().st_mtime < before:
                    found.append(path.name)
        return found


class Copies:
    def __init__(self, folder: Path, files: SourceFiles) -> None:
        self._folder, self._files = folder, files

    @classmethod
    def configured(cls) -> Copies | None:
        """None: Jess makes no backup, as in development."""
        settings = get_settings()
        folder = settings.backups.sources
        return None if folder is None else cls(folder, SourceFiles(settings.sources.root))

    def keep(self, sha256: str) -> None:
        """Copy it, unless it is there already. `FileNotFoundError`: the file itself is gone."""
        copy = self._folder / self._files.path(sha256).name
        if not copy.is_file():
            _to_disk(copy, self._files.path(sha256))

    def bring_back(self, sha256: str) -> bool:
        """Put a file that is missing back from its copy; False when there is none."""
        copy, path = self._folder / self._files.path(sha256).name, self._files.path(sha256)
        if path.is_file():
            return True
        if not copy.is_file():
            return False
        _to_disk(path, copy)
        return True

    def tidy(self, used: Collection[str]) -> None:
        """
        Delete the copies no source needed for 15 days: the bucket's stay.

        A hidden mark beside a copy says since when: the copy itself never changes, or it would be sent again.
        """
        before = time.time() - _KEPT_SECONDS
        for copy in list(_names(self._folder)):
            mark = copy.with_name(f".{copy.name}{_UNUSED}")
            if copy.name in used:
                mark.unlink(missing_ok=True)
            elif not mark.exists():
                mark.touch()
            elif mark.stat().st_mtime < before:
                copy.unlink(missing_ok=True)
                mark.unlink(missing_ok=True)
