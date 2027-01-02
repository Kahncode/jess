"""
The files of projects in the data repository (tech §4.9): `files/<project>/`, each save one commit, whose id is the version.

- `swap`: files take their place, go or change name in one commit, or nothing changes: what was there is only set aside
  until the commit is made, so a full disk leaves it whole.
- `read`: a file as it is or as it was, as an open file, never whole in memory. Never a pointer of git LFS.
- `log`: the versions of one file, also from before it was renamed.
- `here`: every file of a folder, once what was changed by hand is committed.

A path is never followed through a link. Every function is blocking, as in `jess.data_repo`.
"""

import io
import os
import stat
import tempfile
import time
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import BinaryIO, cast

from jess import data_lfs
from jess.data_repo import Area, Commit, DataRepo, DataRepoError

_FOLDER = Area.FILES.folder
# A larger one is read from the disk
_IN_MEMORY = 1024 * 1024
# Longer than an upload takes
_LEFT_BEHIND_SECONDS = 2 * 24 * 3600
# As `Commit`, with whose words it brought
_OWN, _OUTSIDE = "own@localhost", "outside@localhost"
_FORM = "--format=%x1e%H%x1f%ct%x1f%an%x1f%ae%x1f%s%x1f"


class FileGoneError(DataRepoError):
    """There is no such file, or not in that version."""


class FileLostError(DataRepoError):
    """Git has its pointer, and the repository no object for it."""

    def __init__(self) -> None:
        super().__init__("This file is missing from the server: a backup may have it")


class NotAPlainFileError(DataRepoError):
    """A link, a folder or a file is where the path leads."""


class PointerError(DataRepoError):
    """Git LFS would take it for a pointer, and read another file in its place."""

    def __init__(self) -> None:
        super().__init__("This is a pointer of Git LFS, not the file it stands for")


@dataclass(frozen=True)
class Maker:
    """Who made a version, and whether someone else's words may be in it: kept with its commit."""

    name: str
    untrusted: bool

    def option(self) -> str:
        return f"--author={self.name} <{_OUTSIDE if self.untrusted else _OWN}>"


# What was changed by hand, and what the repository commits by itself, such as on going back to a time
OUTSIDE_EDIT = Maker("you", untrusted=True)


@dataclass(frozen=True)
class FileCommit(Commit):
    maker: Maker
    # What it was called then
    path: str


@dataclass(frozen=True)
class OpenFile:
    """The caller closes `file`."""

    file: BinaryIO
    size: int


class FilesRepo(DataRepo):
    """Its paths are those in `files/`: `<project>/plan.md`."""

    def staged(self) -> Path:
        """A new path on the same disk, for a file that `swap` then moves in its place."""
        folder = self.root / ".git" / "jess.files"
        folder.mkdir(parents=True, exist_ok=True)
        return folder / uuid.uuid4().hex

    def clear_staged(self) -> None:
        """What an upload or a process cut short left."""
        before = time.time() - _LEFT_BEHIND_SECONDS
        for path in (self.root / ".git" / "jess.files").glob("*"):
            if path.stat().st_mtime < before:
                path.unlink(missing_ok=True)

    def swap(self, changes: Mapping[str, Path | None], summary: str, maker: Maker) -> str | None:
        """Each path becomes this staged file, or goes (None). The commit, None when nothing is different."""
        for path, new in changes.items():
            if new is not None and _is_pointer(path, new):
                raise PointerError
        with self._open():
            return self._swapped(changes, summary, maker)

    def rename(self, path: str, to: str, summary: str, maker: Maker) -> str | None:
        """The same content under another name, which takes no room."""
        held = self.staged()
        with self._open():
            os.link(self._locate(path), held)
            try:
                return self._swapped({path: None, to: held}, summary, maker)
            finally:
                held.unlink(missing_ok=True)

    def read(self, path: str, commit: str | None = None) -> OpenFile:
        """The file as it is, or as this commit of its `log` left it."""
        if commit is None:
            return self._whole(path, _open_plain(self._locate(path)))
        then = next((each for each in self.log(path) if each.id == commit), None)
        if then is None:
            raise FileGoneError(f"No version {commit} of this file")  # noqa: TRY003, EM102
        blob = f"{commit}:{_FOLDER}/{then.path}"
        if int(self._git("cat-file", "-s", blob)) <= _IN_MEMORY:
            # It takes no room, so a full disk doesn't stop it
            return self._whole(then.path, io.BytesIO(self._run("cat-file", "blob", blob)))
        # Unlinked from the start: it goes when it is closed
        file = cast("BinaryIO", tempfile.TemporaryFile(dir=self.staged().parent))  # noqa: SIM115 - the caller closes it
        try:
            self._run("cat-file", "blob", blob, into=file)
        except BaseException:
            file.close()
            raise
        return self._whole(then.path, file)

    def log(self, path: str) -> list[FileCommit]:
        """
        The commits that left this file there, the newest first, also under the names it had before.

        It takes no lock, as no commit ever changes: reading never waits for a save.
        """
        # Git's own `--follow` takes a file that looks like another, of any project, for a copy of it. Only the project's
        # commits are read here, and only a commit that renames one file, whole, and does nothing else is a rename
        folder = f"{_FOLDER}/{path.partition('/')[0]}/"
        listed = os.fsdecode(
            self._run("log", "-z", "--name-status", "--find-renames=100%", _FORM, "HEAD", "--", folder)
        )
        called, found = f"{_FOLDER}/{path}", list[FileCommit]()
        for entry in listed.split("\x1e")[1:]:
            commit, at, name, whose, summary, changed = entry.split("\x1f", 5)
            left, renamed = _left_by(changed.strip("\n\0").split("\0"))
            if called not in left:
                continue
            when, maker = datetime.fromtimestamp(int(at), UTC), _maker_of(name, whose)
            found.append(FileCommit(commit, when, summary, maker, called.removeprefix(f"{_FOLDER}/")))
            called = renamed or called
        return found

    def here(self, folder: str, known: Mapping[str, str]) -> dict[str, tuple[str, int]]:
        """
        Every file in this folder, with its version and its size, what was changed by hand committed first.

        `known`: the versions the caller has. One whose content is still the file's stays its version, such as after an
        undo, which brings it back in a commit of its own.
        """
        with self._open():
            if (self.root / _FOLDER / folder).is_dir() or self._blobs(folder):
                self._git("add", "--all", "--force", "--", f"{_FOLDER}/{folder}")
                self._commit(Area.FILES, "outside edit", OUTSIDE_EDIT.option())
            blobs = self._blobs(folder)
            asked = [(path, version) for path, version in known.items() if path in blobs]
            names = "".join(f"{version}:{_FOLDER}/{path}\n" for path, version in asked)
            answered = self._run("cat-file", "--batch-check=%(objectname)", given=os.fsencode(names))
        then = dict(zip((path for path, _ in asked), answered.decode("utf-8", "replace").splitlines(), strict=True))
        found: dict[str, tuple[str, int]] = {}
        for path, blob in blobs.items():
            version = known[path] if then.get(path) == blob else self.log(path)[0].id
            found[path] = version, self._locate(path).stat().st_size
        return found

    def _blobs(self, folder: str) -> dict[str, str]:
        listed = os.fsdecode(self._run("ls-tree", "-r", "-z", "HEAD", "--", f"{_FOLDER}/{folder}/"))
        rows = (line.split("\t", 1) for line in listed.split("\0") if line)
        # Only files: a link put there by hand is committed as one, and never followed
        plain = {path: about.split(" ")[2] for about, path in rows if about.startswith("100")}
        return {path.removeprefix(f"{_FOLDER}/"): blob for path, blob in plain.items()}

    def _swapped(self, changes: Mapping[str, Path | None], summary: str, maker: Maker) -> str | None:
        aside: dict[Path, Path] = {}
        placed: list[Path] = []
        try:
            # Those that go first: one may leave its name to a folder, or a folder's to a file
            for path, new in sorted(changes.items(), key=lambda change: change[1] is not None):
                at = self._locate(path)
                if at.exists():
                    aside[at] = self.staged()
                    at.rename(aside[at])
                if new is None:
                    self._leave(at.parent)
                else:
                    at.parent.mkdir(parents=True, exist_ok=True)
                    new.rename(at)
                    placed.append(at)
            self._git("add", "--all", "--force", "--", *(f"{_FOLDER}/{path}" for path in changes))
            made = self._commit(Area.FILES, summary, maker.option())
        except BaseException:
            for at in placed:
                at.unlink(missing_ok=True)
                if at not in aside:
                    self._leave(at.parent)
            for at, was in aside.items():
                at.parent.mkdir(parents=True, exist_ok=True)
                was.rename(at)
            raise
        for was in aside.values():
            was.unlink(missing_ok=True)
        return self._git("rev-parse", "HEAD") if made else None

    def _leave(self, folder: Path) -> None:
        """A folder goes with its last file, as git has it."""
        while folder != self.root / _FOLDER and folder.is_dir() and not any(folder.iterdir()):
            folder.rmdir()
            folder = folder.parent

    def _locate(self, path: str) -> Path:
        """Where the file is, or would be: never outside `files/`, nor through a link."""
        parts = path.split("/")
        if {"", ".", ".."} & set(parts) or "\0" in path:
            raise NotAPlainFileError(f"{path!r} isn't the path of a file")  # noqa: TRY003, EM102
        at = self.root / _FOLDER
        for number, part in enumerate(("", *parts)):
            at /= part
            try:
                mode = at.lstat().st_mode
            except FileNotFoundError:
                continue
            if not (stat.S_ISREG(mode) if number == len(parts) else stat.S_ISDIR(mode)):
                raise NotAPlainFileError(f"{'/'.join(parts[:number])} isn't a plain file or folder")  # noqa: TRY003, EM102
        return at

    def _whole(self, path: str, file: BinaryIO) -> OpenFile:
        """The file, or the object its pointer names."""
        try:
            size = file.seek(0, os.SEEK_END)
            file.seek(0)
            start = file.read(data_lfs.POINTER_BYTES + 1)
            file.seek(0)
        except BaseException:
            file.close()
            raise
        if (sha256 := data_lfs.pointer_of(path, start)) is None:
            return OpenFile(file, size)
        file.close()
        try:
            held = data_lfs.object_path(self.root / ".git", sha256).open("rb")
        except FileNotFoundError:
            raise FileLostError from None
        return OpenFile(held, os.fstat(held.fileno()).st_size)


def _left_by(changed: Sequence[str]) -> tuple[set[str], str | None]:
    """The files that a commit left there, from git's list, and what the one it renamed was called, if that is all it did."""
    left, renamed, at = set[str](), None, 0
    while at < len(changed):
        kind = changed[at][:1]
        paths = changed[at + 1 : at + (3 if kind == "R" else 2)]
        at += 1 + len(paths)
        if kind != "D":
            left.add(paths[-1])
        if kind == "R" and len(paths) + 1 == len(changed):
            renamed = paths[0]
    return left, renamed


def _maker_of(name: str, whose: str) -> Maker:
    return Maker(name, untrusted=whose == _OUTSIDE) if whose in {_OWN, _OUTSIDE} else OUTSIDE_EDIT


def _is_pointer(path: str, new: Path) -> bool:
    with new.open("rb") as file:
        return data_lfs.pointer_of(path, file.read(data_lfs.POINTER_BYTES + 1)) is not None


def _open_plain(at: Path) -> BinaryIO:
    try:
        # O_NOFOLLOW: should it become a link since it was looked at
        return os.fdopen(os.open(at, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)), "rb")
    except FileNotFoundError:
        raise FileGoneError("There is no such file") from None  # noqa: TRY003, EM101
