"""The changes to one file of a project. Each starts from a version, and is refused once the file has a newer one."""

from contextlib import suppress
from pathlib import Path
from typing import Self
from uuid import UUID

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import Preset
from jess.commands.items.create import example_item
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.project_files.choosing import place_for
from jess.commands.project_files.in_jess import files_repo, in_files
from jess.commands.project_files.paths import checked_path
from jess.commands.project_files.places import (
    Made,
    NoSuchProjectFileError,
    OldVersionError,
    PathTakenError,
    place_of,
)
from jess.commands.project_files.reading import ProjectFileView
from jess.commands.project_files.rows import add_row, change_row, find_row, lock_files, project, rows_of, settle
from jess.db.project_file_models import ProjectFile


async def staged(session: AsyncSession, content: bytes) -> Path:
    """A file for `SaveProjectFile`, from what is in memory."""
    path = files_repo(session).staged()

    def write() -> None:
        try:
            path.write_bytes(content)
        except BaseException:
            path.unlink(missing_ok=True)
            raise

    await in_files(write)
    return path


class SaveProjectFile(Command[ProjectFileView]):
    """A new file, or a new version of one. The content is a file of `staged`, which is gone once it is saved."""

    command = "project_files.save"
    project_id: UUID
    path: str
    # The version it started from; None: there is no such file yet
    from_version: str | None
    content: Path
    made: Made

    async def prepare(self, session: AsyncSession) -> None:
        await settle(session, self.project_id)

    async def apply(self, session: AsyncSession) -> Done[ProjectFileView]:
        of_project, path = await lock_files(session, self.project_id), checked_path(self.path)
        row = next((each for each in await rows_of(session, self.project_id) if each.path == path), None)
        if row is not None and self.from_version is None:
            raise PathTakenError
        if self.from_version != (row.version if row else None):
            raise OldVersionError(row.version if row else None)
        name = row.place if row else await place_for(session, of_project)
        place = place_of(session, name)
        kept = await place.save(self.project_id, path, self.content, self.from_version, self.made)
        if row is None:
            row = await add_row(session, self.project_id, name, kept, self.made)
        elif kept.version != row.version:
            await change_row(session, row.id, kept, self.made)
        said = "Added" if self.from_version is None else "Saved"
        view = ProjectFileView.of(await find_row(session, row.id))
        return Done(f'{said} {path} in "{of_project.title}"', view, space_id=of_project.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        content = await staged(session, b"# The plan\n")
        made = Made("you", untrusted=False)
        home = await example_item(session, "Repaint the hull", preset=Preset.PROJECT)
        return cls(project_id=home.id, path="plan.md", from_version=None, content=content, made=made)


async def example_file(session: AsyncSession) -> ProjectFileView:
    """One with two versions, for an example."""
    first = (await execute(session, await SaveProjectFile.example(session), actor=Actor.YOU)).value
    content, made = await staged(session, b"# The plan\n\nSand it first.\n"), Made("you", untrusted=False)
    again = {"project_id": first.project_id, "path": first.path, "from_version": first.version}
    return (await execute(session, SaveProjectFile(**again, content=content, made=made), actor=Actor.YOU)).value


class _OfOneFile[T](Command[T]):
    file_id: UUID
    from_version: str

    async def prepare(self, session: AsyncSession) -> None:
        # One removed by hand is no longer there
        with suppress(NoSuchProjectFileError):
            await settle(session, (await find_row(session, self.file_id)).project_id)

    async def _row(self, session: AsyncSession) -> tuple[ProjectFile, UUID]:
        row = await find_row(session, self.file_id)
        await lock_files(session, row.project_id)
        row = await find_row(session, self.file_id)
        if row.version != self.from_version:
            raise OldVersionError(row.version)
        return row, (await project(session, row.project_id)).space_id


class BringBackVersion(_OfOneFile[ProjectFileView]):
    """An earlier version, as a new one: none is ever lost."""

    command = "project_files.bring_back"
    version: str

    async def apply(self, session: AsyncSession) -> Done[ProjectFileView]:
        row, space_id = await self._row(session)
        place, whole = place_of(session, row.place), (row.project_id, row.path)
        then = next((each for each in await place.versions(*whole) if each.id == self.version), None)
        if then is None:
            raise NoSuchProjectFileError("No such version of this file")  # noqa: EM101, TRY003
        made = Made("you", untrusted=then.made.untrusted)
        kept = await place.bring_back(*whole, self.version, self.from_version, made)
        if kept.version != row.version:
            await change_row(session, row.id, kept, made)
        view = ProjectFileView.of(await find_row(session, row.id))
        return Done(f"Brought back {row.path} as it was on {then.at:%d/%m/%y}", view, space_id=space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        file = await example_file(session)
        first = (await place_of(session, file.place).versions(file.project_id, file.path))[-1]
        return cls(file_id=file.id, from_version=file.version, version=first.id)


class RenameProjectFile(_OfOneFile[ProjectFileView]):
    command = "project_files.rename"
    path: str

    async def apply(self, session: AsyncSession) -> Done[ProjectFileView]:
        row, space_id = await self._row(session)
        path, was = checked_path(self.path), row.path
        if path != was:
            made = Made("you", row.untrusted)
            kept = await place_of(session, row.place).rename(row.project_id, was, path, self.from_version, made)
            await change_row(session, row.id, kept, Made(row.made_by, row.untrusted))
        return Done(f"Renamed {was} to {path}", ProjectFileView.of(await find_row(session, row.id)), space_id=space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        file = await example_file(session)
        return cls(file_id=file.id, from_version=file.version, path="work/the plan.md")


class RemoveProjectFile(_OfOneFile[None]):
    """Its versions stay in the history, from which an undo brings it back."""

    command = "project_files.remove"

    async def apply(self, session: AsyncSession) -> Done[None]:
        row, space_id = await self._row(session)
        made = Made("you", untrusted=False)
        await place_of(session, row.place).remove(row.project_id, row.path, self.from_version, made)
        await session.execute(delete(ProjectFile).where(ProjectFile.id == row.id))
        return Done(f"Removed {row.path}", None, space_id=space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        file = await example_file(session)
        return cls(file_id=file.id, from_version=file.version)
