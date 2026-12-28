"""
The dumps on the disk: `imports/<id>/`, which only Jess has, and no backup (tech §1.13, §4.8).

Its files are numbered, `added/` as you sent them and `files/` once unpacked: no name from a dump is ever a path here.
Every method blocks: call it in a thread.
"""

import os
import shutil
import time
from http import HTTPStatus
from pathlib import Path
from uuid import UUID

from jess.commands.layer import CommandError
from jess.settings import get_settings


class NoImportsFolderError(CommandError):
    status = HTTPStatus.SERVICE_UNAVAILABLE
    code = "no_imports_folder"

    def __init__(self) -> None:
        super().__init__("I have no folder to keep what you import in")


class Dump:
    def __init__(self, root: Path, import_id: UUID) -> None:
        self.root = root / str(import_id)
        self.added, self.files = self.root / "added", self.root / "files"

    def is_there(self) -> bool:
        return self.root.is_dir()

    def received(self, number: int) -> int:
        """How much of a file is there: only the disk knows where a cut upload stopped."""
        try:
            return (self.added / str(number)).stat().st_size
        except FileNotFoundError:
            return 0

    def append(self, number: int, content: bytes) -> None:
        self.added.mkdir(parents=True, exist_ok=True)
        with (self.added / str(number)).open("ab") as file:
            file.write(content)
            file.flush()
            os.fsync(file.fileno())

    def file(self, number: int) -> Path:
        return self.files / str(number)

    def start_unpacking(self) -> None:
        """From nothing: a job cut short may have left some."""
        shutil.rmtree(self.files, ignore_errors=True)
        self.files.mkdir()

    def end_unpacking(self) -> None:
        shutil.rmtree(self.added, ignore_errors=True)

    def delete(self) -> None:
        if self.root.exists():
            shutil.rmtree(self.root)


class Dumps:
    def __init__(self, root: Path) -> None:
        self._root = root

    @classmethod
    def configured(cls) -> Dumps:
        if (root := get_settings().imports.root) is None:
            raise NoImportsFolderError
        return cls(root)

    def of(self, import_id: UUID) -> Dump:
        return Dump(self._root, import_id)

    def all(self) -> dict[UUID, float]:
        """Those on the disk, and how many seconds ago each last changed."""
        found: dict[UUID, float] = {}
        for path in self._root.iterdir() if self._root.is_dir() else ():
            try:
                found[UUID(path.name)] = time.time() - path.stat().st_mtime
            except ValueError, FileNotFoundError:
                continue
        return found
