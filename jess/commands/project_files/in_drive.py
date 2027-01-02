"""
The place in Google Drive: a folder "Jess" with one for each project, or a folder of yours (tech §4.9, D221).

`secrets` holds each write to the project's folder, to the version it is of, and to what nobody else sees. What is there
now is read again for each command, so what you changed there is never taken for what Jess last knew.
"""

import hashlib
from collections.abc import Awaitable, Callable, Mapping
from io import BytesIO
from pathlib import Path
from uuid import UUID

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.project_files.drive_account import (
    TOO_LARGE,
    ProjectDrive,
    forget_folder,
    make_project_folder,
    open_drive,
)
from jess.commands.project_files.drive_listing import Listing
from jess.commands.project_files.drive_versions import (
    all_versions,
    file_of,
    first_name,
    keep_version,
    kept_now,
    known_versions,
    name_after_rename,
    revision_of,
)
from jess.commands.project_files.in_jess import in_files
from jess.commands.project_files.paths import checked_path
from jess.commands.project_files.places import (
    DRIVE,
    AsksFirstError,
    CantKeepError,
    Kept,
    Made,
    NoSuchProjectFileError,
    OldVersionError,
    Outside,
    PathTakenError,
    Place,
    PlaceFailedError,
    Version,
    register_place,
)
from jess.data_files import OpenFile
from jess.db.database import on_failure
from jess.db.project_file_models import ProjectFile
from jess.providers.files import MOST_BYTES
from jess.providers.project_files import GOOGLE_DOCUMENT, FileInFolder, FileVersion, SeenByOthersError

_SHARED = "Others see this in Drive, so I save there only once you said yes"
_DOCUMENT = "This is a Google document, which has no version I can keep: I write in it only once you said yes"


@register_place
class InDrive(Place):
    name = DRIVE
    # The trash is emptied after 30 days
    keeps_removed = False

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(session)
        self._drives: dict[UUID, ProjectDrive] = {}
        self._listed: dict[UUID, Listing] = {}

    async def files(self, project_id: UUID, known: Mapping[str, str] | None = None) -> list[Kept]:
        self._listed.pop(project_id, None)
        here = (await self._listing(project_id)).files
        rows = await known_versions(self._session, [each.external_id for each in here.values()])
        return [
            kept_now(path, each, rows.get(each.external_id, []), (known or {}).get(path)) for path, each in here.items()
        ]

    async def read(self, project_id: UUID, path: str, version: str | None = None) -> OpenFile:
        content = await self._content(project_id, await self._file(project_id, path), version)
        return OpenFile(BytesIO(content), len(content))

    async def save(self, project_id: UUID, path: str, content: Path, was: str | None, made: Made) -> Kept:
        path = checked_path(path)
        here = await self._current(project_id, path, was)
        if (await in_files(lambda: content.stat().st_size)) > MOST_BYTES:
            raise CantKeepError(TOO_LARGE)
        new = await in_files(content.read_bytes)
        if was is None:
            if here is not None:
                raise PathTakenError
            return await self._add(project_id, path, new, made)
        assert here is not None  # noqa: S101 - `_current`
        return await self._put(project_id, Kept(path, was, here.size), here, new, made, f"save {path}")

    async def versions(self, project_id: UUID, path: str) -> list[Version]:
        file = await self._file(project_id, path)
        if file.own_document:
            there = (FileVersion(id=file.version, at=file.modified_at),)
        else:
            drive = await self._drive(project_id)
            with drive.said():
                there = await drive.files.versions(file.external_id)
        rows = (await known_versions(self._session, [file.external_id])).get(file.external_id, [])
        return all_versions(file.external_id, there, rows)

    async def bring_back(self, project_id: UUID, path: str, version: str, was: str, made: Made) -> Kept:
        here = await self._current(project_id, path, was)
        assert here is not None  # noqa: S101 - `_current`
        content = await self._content(project_id, here, version)
        return await self._put(project_id, Kept(path, was, here.size), here, content, made, f"bring back {path}")

    async def rename(self, project_id: UUID, path: str, to: str, was: str, made: Made) -> Kept:
        to = checked_path(to)
        here = await self._current(project_id, path, was)
        assert here is not None  # noqa: S101 - `_current`
        if to in (await self._listing(project_id)).files:
            raise PathTakenError
        await self._move(project_id, here, to)
        name = await name_after_rename(self._session, here)
        return Kept(to, await keep_version(self._session, here, made, f"rename {path} to {to}", name), here.size)

    async def remove(self, project_id: UUID, path: str, was: str, made: Made) -> None:  # noqa: ARG002
        here = await self._current(project_id, path, was)
        assert here is not None  # noqa: S101 - `_current`
        await self._throw(project_id, here)

    async def put_back(self, project_id: UUID, gone: str | None, kept: Kept | None, made: Made, summary: str) -> None:
        drive, listing = await self._drive(project_id), await self._listing(project_id)
        if kept is None:
            if gone is not None and (there := listing.files.get(gone)) is not None:
                await self._throw(project_id, there)
            return
        file_id = file_of(kept.version)
        here = next(((path, each) for path, each in listing.files.items() if each.external_id == file_id), None)
        if here is None:
            await self._do(project_id, lambda: drive.files.put_back(file_id))
            file = await self._file(project_id, kept.path)
            version = file.version
            on_failure(self._session, lambda: drive.files.remove(file_id, version))
        else:
            path, file = here
            if path != kept.path:
                await self._move(project_id, file, kept.path)
                file = await self._file(project_id, kept.path)
        if revision_of(kept.version) != file.version and not file.own_document:
            content = await self._content(project_id, file, kept.version)
            await self._put(project_id, kept, file, content, made, summary)

    async def check_leaves(self, project_id: UUID, path: str) -> None:
        file, drive = await self._file(project_id, path), await self._drive(project_id)
        if file.own_document:
            words = "It is a Google document, which is no file to move: it stays in Drive"
            raise CantKeepError(words)
        if file.others_see:
            words = "Others see it in Drive, and I take nothing away from them: it stays there"
            raise CantKeepError(words)
        drive.check_writes()

    async def outside(self, project_id: UUID, path: str) -> Outside:
        file, drive = await self._file(project_id, path), await self._drive(project_id)
        with drive.said():
            comments = await drive.files.comments(file.external_id) or ()
        return Outside(drive.account.id, file.external_id, comments)

    async def _drive(self, project_id: UUID) -> ProjectDrive:
        if project_id not in self._drives:
            self._drives[project_id] = await open_drive(self._session, project_id)
        return self._drives[project_id]

    async def _listing(self, project_id: UUID) -> Listing:
        """A folder that is gone says so while a file is known in it: none is ever taken for removed then."""
        if project_id in self._listed:
            return self._listed[project_id]
        drive, found = await self._drive(project_id), None
        if drive.folder is not None:
            with drive.said():
                found = await drive.files.inside(drive.folder)
            if found is None:
                of_it = ProjectFile.project_id == project_id, ProjectFile.place == DRIVE
                if drive.yours or (await self._session.execute(select(exists().where(*of_it)))).scalar_one():
                    words = "the project's folder isn't in Drive any more, or isn't among what you let me see"
                    raise PlaceFailedError(words)
                await forget_folder(self._session, project_id)
                del self._drives[project_id]
        self._listed[project_id] = Listing(found or ())
        return self._listed[project_id]

    async def _file(self, project_id: UUID, path: str) -> FileInFolder:
        if (found := (await self._listing(project_id)).files.get(path)) is None:
            raise NoSuchProjectFileError
        return found

    async def _current(self, project_id: UUID, path: str, was: str | None) -> FileInFolder | None:
        """The file, once it is sure to be the version the change started from."""
        path = checked_path(path)
        known = {} if was is None else {path: was}
        here = next((each for each in await self.files(project_id, known) if each.path == path), None)
        if was is not None and (here is None or here.version != was):
            raise OldVersionError(None if here is None else here.version)
        return None if here is None else await self._file(project_id, path)

    async def _content(self, project_id: UUID, file: FileInFolder, version: str | None) -> bytes:
        version = version or first_name(file)
        if file_of(version) != file.external_id or (file.own_document and version != first_name(file)):
            raise NoSuchProjectFileError("No such version of this file")  # noqa: EM101, TRY003
        drive = await self._drive(project_id)
        with drive.said():
            content = await drive.files.read(file, revision_of(version))
        if content is None:
            raise NoSuchProjectFileError("Drive has no such version of this file any more")  # noqa: EM101, TRY003
        return content

    async def _folder(self, project_id: UUID, path: str) -> str:
        """The one this path is in, made with those above it if they aren't there."""
        listing, drive = await self._listing(project_id), await self._drive(project_id)
        above = tuple(path.split("/")[:-1])
        if (folder := drive.folder) is None:
            with drive.said():
                folder = await make_project_folder(self._session, project_id, drive)
            self._drives.pop(project_id)
        for depth in range(1, len(above) + 1):
            here = above[:depth]
            if here not in listing.folders:
                inside = folder
                listing.folders[here] = await self._asking(
                    project_id,
                    lambda inside=inside, name=here[-1]: drive.files.make_folder(name, inside),
                )
            folder = listing.folders[here]
        return folder

    async def _add(self, project_id: UUID, path: str, content: bytes, made: Made) -> Kept:
        folder, drive = await self._folder(project_id, path), await self._drive(project_id)
        name = path.rpartition("/")[2]
        file = await self._asking(project_id, lambda: drive.files.add(name, folder, content), folder=folder)
        on_failure(self._session, lambda: drive.files.remove(file.external_id, file.version))
        self._listed.pop(project_id, None)
        return Kept(path, await keep_version(self._session, file, made, f"add {path}"), len(content))

    async def _put(  # noqa: PLR0913, PLR0917 - a version's parts
        self, project_id: UUID, was: Kept, file: FileInFolder, content: bytes, made: Made, summary: str
    ) -> Kept:
        """A new version, unless the file holds the same already."""
        drive = await self._drive(project_id)
        if file.own_document:
            raise AsksFirstError(_DOCUMENT, drive.account.id, file_id=_as_text(file))
        if hashlib.md5(content).hexdigest() == file.md5:  # noqa: S324 - as Google names what is in a file
            return Kept(was.path, was.version, len(content))
        new = await self._asking(
            project_id, lambda: drive.files.save(file.external_id, file.version, content), file=_as_text(file)
        )

        async def take_back() -> None:
            before = await drive.files.read(file, file.version)
            if before is not None:
                await drive.files.save(file.external_id, new.version, before)

        on_failure(self._session, take_back)
        self._listed.pop(project_id, None)
        return Kept(was.path, await keep_version(self._session, new, made, summary), len(content))

    async def _move(self, project_id: UUID, file: FileInFolder, to: str) -> None:
        folder, drive = await self._folder(project_id, to), await self._drive(project_id)
        name, before = to.rpartition("/")[2], file.folder or folder
        rename = drive.files.rename
        await self._do(project_id, lambda: rename(file.external_id, file.version, name, folder))
        on_failure(self._session, lambda: _ended(rename(file.external_id, file.version, file.name, before)))

    async def _throw(self, project_id: UUID, file: FileInFolder) -> None:
        drive = await self._drive(project_id)
        await self._do(project_id, lambda: drive.files.remove(file.external_id, file.version))
        on_failure(self._session, lambda: drive.files.put_back(file.external_id))

    async def _do(self, project_id: UUID, write: Callable[[], Awaitable[object]]) -> None:
        await self._asking(project_id, write)
        self._listed.pop(project_id, None)

    async def _asking[T](
        self, project_id: UUID, write: Callable[[], Awaitable[T]], *, file: str | None = None, folder: str | None = None
    ) -> T:
        drive = await self._drive(project_id)
        try:
            with drive.said():
                return await write()
        except SeenByOthersError as error:
            raise AsksFirstError(_SHARED, drive.account.id, file_id=file, folder_id=folder) from error


def _as_text(file: FileInFolder) -> str | None:
    """Its id, when an effect can write it (`jess.commands.drive.filing.ChangeFile`)."""
    return file.external_id if file.kind == GOOGLE_DOCUMENT or file.kind.startswith("text/") else None


async def _ended(doing: Awaitable[object]) -> None:
    await doing
