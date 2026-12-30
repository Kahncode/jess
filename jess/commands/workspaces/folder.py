"""
The files of one workspace. Nothing in a name or a link leads out of its folder, whichever way a file goes.

Every method blocks: call it in a thread, with the workspace locked (`jess.commands.workspaces.kept`).
"""

import hashlib
import os
import shutil
import time
import uuid
from collections.abc import Collection, Iterator, Mapping
from contextlib import suppress
from dataclasses import dataclass, field
from http import HTTPStatus
from pathlib import Path, PurePosixPath
from uuid import UUID

from jess.commands.layer import CommandError
from jess.sandbox.files import inside
from jess.settings import get_settings

# A folder with no workspace, once nothing can still be making it
_LEFT_BEHIND_SECONDS = 3600


class NoWorkspacesFolderError(CommandError):
    status = HTTPStatus.SERVICE_UNAVAILABLE
    code = "no_workspaces_folder"

    def __init__(self) -> None:
        super().__init__("I have no folder to work with files in")


class OutsideWorkspaceError(CommandError):
    code = "outside_workspace"

    def __init__(self, name: str) -> None:
        super().__init__(f"{name[:200]!r} isn't a file of this task: its name or a link leads elsewhere")


@dataclass(frozen=True)
class Held:
    """What a workspace holds. An empty folder is its name with a / at the end."""

    files: dict[str, bytes]
    # Links, and what is no file: never followed nor sent
    refused: tuple[str, ...]

    def digests(self) -> dict[str, str]:
        return {name: digest(content) for name, content in self.files.items()}


@dataclass
class _Walked:
    files: list[str] = field(default_factory=list)
    empty: list[str] = field(default_factory=list)
    refused: list[str] = field(default_factory=list)


def digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def root() -> Path:
    if (configured := get_settings().workspaces.root) is None:
        raise NoWorkspacesFolderError
    return configured


class Folder:
    def __init__(self, workspace_id: UUID, within: str = "") -> None:
        """`within`: a folder of its own beside the workspaces, for files that aren't a task's."""
        self._root = root() / within / str(workspace_id)

    def path(self, name: str) -> Path:
        """Of a file inside, there or not. `OutsideWorkspaceError`: its name, or a link on the way, leads elsewhere."""
        if not inside(name):
            raise OutsideWorkspaceError(name)
        path = self._root
        for part in PurePosixPath(name).parts:
            path /= part
            if path.is_symlink():
                raise OutsideWorkspaceError(name)
        # Whatever else a name can do on another system
        if not path.resolve().is_relative_to(self._root.resolve()):
            raise OutsideWorkspaceError(name)
        return path

    def sizes(self) -> dict[str, int]:
        return {name: self.path(name).stat().st_size for name in self._walk().files}

    def read(self) -> Held:
        walked = self._walk()
        files = {name: self.path(name).read_bytes() for name in walked.files}
        return Held(files | {f"{name}/": b"" for name in walked.empty}, tuple(walked.refused))

    def change(self, files: Mapping[str, bytes], gone: Collection[str] = ()) -> list[str]:
        """Write these, and delete those. Return the names that can't be files here, such as one inside a file."""
        for name in gone:
            with suppress(OSError):
                path = self.path(name)
                path.rmdir() if name.endswith("/") else path.unlink()
                for folder in path.parents:
                    if folder == self._root:
                        break
                    folder.rmdir()
        refused = []
        for name, content in files.items():
            try:
                self._write(name, content)
            except OSError, OutsideWorkspaceError:
                refused.append(name)
        return refused

    def _write(self, name: str, content: bytes) -> None:
        path = self.path(name)
        if name.endswith("/"):
            path.mkdir(parents=True, exist_ok=True)
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(f".{uuid.uuid4().hex}.part")
        try:
            part.write_bytes(content)
            part.replace(path)
        finally:
            part.unlink(missing_ok=True)

    def delete(self) -> None:
        # Links are removed, never followed
        shutil.rmtree(self._root, ignore_errors=True)

    def _walk(self) -> _Walked:
        found = _Walked()
        for top, folders, files in os.walk(self._root):
            here = Path(top).relative_to(self._root)
            for name in [*folders, *files]:
                path, said = Path(top, name), (here / name).as_posix()
                if path.is_symlink() or not (path.is_dir() or path.is_file()) or not inside(said):
                    found.refused.append(said)
                elif path.is_file():
                    found.files.append(said)
            if not folders and not files and here.parts and inside(here.as_posix()):
                found.empty.append(here.as_posix())
        found.files.sort()
        return found


def left_behind(known: Collection[UUID]) -> Iterator[UUID]:
    """The folders no workspace has: of a chat you deleted, or that Jess went back from."""
    before = time.time() - _LEFT_BEHIND_SECONDS
    if not (folder := root()).is_dir():
        return
    for path in folder.iterdir():
        with suppress(ValueError, FileNotFoundError):
            if (workspace_id := UUID(path.name)) not in known and path.stat().st_mtime < before:
                yield workspace_id
