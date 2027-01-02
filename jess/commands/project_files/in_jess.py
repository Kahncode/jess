"""
The place in Jess: `data/files/<project>/`, a folder of the data repository for each project, by its id (tech §4.9).

A version is a commit. Git holds a text itself, and a pointer of git LFS to anything else (`jess.data_lfs`).
"""

import errno
import shutil
from collections.abc import Callable, Mapping
from contextlib import suppress
from pathlib import Path
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.project_files.paths import checked_path
from jess.commands.project_files.places import (
    JESS,
    BadPathError,
    DiskFullError,
    Kept,
    Made,
    NoSuchProjectFileError,
    OldVersionError,
    PathTakenError,
    Place,
    PlaceFailedError,
    Version,
    register_place,
)
from jess.data_files import FileGoneError, FilesRepo, Maker, NotAPlainFileError, OpenFile, PointerError
from jess.data_repo import DataRepoError
from jess.db.database import data_root, in_thread_to_its_end, on_failure

_FULL = ("no space left on device", "disk quota exceeded")
_MOST_VERSIONS = 1000
_TAKEN_BACK = "take back what was not kept"


def files_repo(session: AsyncSession) -> FilesRepo:
    if (root := data_root(session)) is None:
        msg = "there is no data folder"
        raise PlaceFailedError(msg)
    return FilesRepo(root)


async def in_files[T](work: Callable[[], T]) -> T:
    """Do it in a thread, to its end, each failure as what the caller may say."""
    try:
        return await in_thread_to_its_end(work)
    except FileGoneError as error:
        raise NoSuchProjectFileError(str(error)) from error
    except NotAPlainFileError as error:
        raise PathTakenError from error
    except PointerError as error:
        raise BadPathError(str(error)) from error
    except (DataRepoError, OSError) as error:
        full = isinstance(error, OSError) and error.errno in {errno.ENOSPC, errno.EDQUOT}
        if full or any(each in str(error).lower() for each in _FULL):
            raise DiskFullError from error
        raise PlaceFailedError(str(error)) from error


@register_place
class InJess(Place):
    name = JESS

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session)
        self._repo = files_repo(session)

    async def files(self, project_id: UUID, known: Mapping[str, str] | None = None) -> list[Kept]:
        folder = str(project_id)
        whole = {f"{folder}/{path}": version for path, version in (known or {}).items()}
        here = await in_files(lambda: self._repo.here(folder, whole))
        return [Kept(path.removeprefix(f"{folder}/"), *each) for path, each in here.items()]

    async def read(self, project_id: UUID, path: str, version: str | None = None) -> OpenFile:
        at = _at(project_id, path)
        return await in_files(lambda: self._repo.read(at, version))

    async def save(self, project_id: UUID, path: str, content: Path, was: str | None, made: Made) -> Kept:
        at = _at(project_id, path)
        here = await self._current(project_id, path, was)
        if was is None and here is not None:
            raise PathTakenError
        return await self._put(at, content, made, was, f"{'add' if was is None else 'save'} {path}")

    async def versions(self, project_id: UUID, path: str) -> list[Version]:
        at = _at(project_id, path)
        listed = await in_files(lambda: self._repo.log(at))
        return [
            Version(each.id, each.at, Made(each.maker.name, each.maker.untrusted), each.summary.partition(": ")[2])
            for each in listed[:_MOST_VERSIONS]
        ]

    async def bring_back(self, project_id: UUID, path: str, version: str, was: str, made: Made) -> Kept:
        at = _at(project_id, path)
        await self._current(project_id, path, was)
        content = await in_files(lambda: self._copy(at, version))
        try:
            return await self._put(at, content, made, was, f"bring back {path}")
        finally:
            content.unlink(missing_ok=True)

    async def rename(self, project_id: UUID, path: str, to: str, was: str, made: Made) -> Kept:
        before, after = _at(project_id, path), _at(project_id, to)
        current = await self._current(project_id, path, was)
        if current is None:
            raise NoSuchProjectFileError
        if await self._current(project_id, to, None) is not None:
            raise PathTakenError
        maker, summary = _maker(made), f"rename {path} to {to}"

        def change() -> str:
            commit = self._repo.rename(before, after, summary, maker)
            on_failure(self._session, lambda: self._rename_back(after, before, was))
            return commit or was

        return Kept(checked_path(to), await in_files(change), current.size)

    async def remove(self, project_id: UUID, path: str, was: str, made: Made) -> None:
        at = _at(project_id, path)
        await self._current(project_id, path, was)

        def change() -> None:
            self._repo.swap({at: None}, f"remove {path}", _maker(made))
            on_failure(self._session, lambda: self._take_back({at: was}))

        await in_files(change)

    async def put_back(self, project_id: UUID, gone: str | None, kept: Kept | None, made: Made, summary: str) -> None:
        changes: dict[str, str | None] = {} if gone is None else {_at(project_id, gone): None}
        if kept is not None:
            changes[_at(project_id, kept.path)] = kept.version

        def change() -> None:
            were = {path: self._repo.log(path)[0].id if self._is_there(path) else None for path in changes}
            now = {path: version for path, version in changes.items() if version or were[path]}
            if self._go_to(now, summary, _maker(made)):
                on_failure(self._session, lambda: self._take_back({path: were[path] for path in now}))

        await in_files(change)

    async def _current(self, project_id: UUID, path: str, was: str | None) -> Kept | None:
        """The file, once it is sure to be the version the change started from."""
        path = checked_path(path)
        known = {} if was is None else {path: was}
        here = next((each for each in await self.files(project_id, known) if each.path == path), None)
        if was is not None and (here is None or here.version != was):
            raise OldVersionError(None if here is None else here.version)
        return here

    async def _put(self, at: str, content: Path, made: Made, was: str | None, summary: str) -> Kept:
        def change() -> tuple[str, int]:
            size = content.stat().st_size
            commit = self._repo.swap({at: content}, summary, _maker(made))
            if commit is not None:
                on_failure(self._session, lambda: self._take_back({at: was}))
            return commit or was or self._repo.log(at)[0].id, size

        return Kept(at.partition("/")[2], *await in_files(change))

    def _take_back(self, files: Mapping[str, str | None]) -> None:
        """Each is again the version it was, whose words are then still those of who made it. None: it wasn't there."""
        self._go_to(files, _TAKEN_BACK, self._maker_then(files))

    def _maker_then(self, files: Mapping[str, str | None]) -> Maker:
        makers = [each.maker for at, version in files.items() for each in self._repo.log(at) if each.id == version]
        return makers[0] if makers else Maker("jess", untrusted=False)

    def _go_to(self, files: Mapping[str, str | None], summary: str, maker: Maker) -> bool:
        """Each is this version from now on, or goes (None), in one commit. False: they were so already."""
        copies: dict[str, Path | None] = {}
        try:
            for at, version in files.items():
                copies[at] = self._copy(at, version) if version else None
            return self._repo.swap(copies, summary, maker) is not None
        finally:
            for copy in copies.values():
                if copy is not None:
                    copy.unlink(missing_ok=True)

    def _rename_back(self, now: str, before: str, version: str) -> None:
        with suppress(FileGoneError):
            self._repo.rename(now, before, _TAKEN_BACK, self._maker_then({before: version}))

    def _is_there(self, at: str) -> bool:
        with suppress(DataRepoError):
            self._repo.read(at).file.close()
            return True
        return False

    def _copy(self, at: str, version: str) -> Path:
        staged = self._repo.staged()
        held = self._repo.read(at, version)
        try:
            with held.file, staged.open("wb") as out:
                shutil.copyfileobj(held.file, out, 1024 * 1024)
        except BaseException:
            staged.unlink(missing_ok=True)
            raise
        return staged


def _at(project_id: UUID, path: str) -> str:
    return f"{project_id}/{checked_path(path)}"


def _maker(made: Made) -> Maker:
    return Maker(made.by, made.untrusted)
