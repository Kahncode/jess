"""
A project's files, from the places they are in to another (features §15): all of them, or none.

Each is copied first, then the rows change, in one transaction: should anything fail, the copies are taken back and
nothing moved. Only once that is committed does a job remove them from where they were, and it is tried until it is
done. Their earlier versions stay in the history of the place they left.
"""

import shutil
from pathlib import Path
from typing import Self
from uuid import UUID

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Command, Done
from jess.commands.project_files.choosing import choose
from jess.commands.project_files.commands import example_file
from jess.commands.project_files.in_jess import files_repo, in_files
from jess.commands.project_files.places import (
    JESS,
    Made,
    NoSuchProjectFileError,
    OldVersionError,
    Place,
    PlaceName,
    place_of,
)
from jess.commands.project_files.rows import change_row, lock_files, rows_of, settle
from jess.db.project_file_models import ProjectFile
from jess.jobs import defer, job


class MoveProjectFiles(Command[int]):
    """The project keeps its files there from now on: how many moved. Moved back by moving again, never by an undo."""

    command = "project_files.move"
    final = True
    project_id: UUID
    to: PlaceName

    async def prepare(self, session: AsyncSession) -> None:
        await settle(session, self.project_id)

    async def apply(self, session: AsyncSession) -> Done[int]:
        of_project = await lock_files(session, self.project_id)
        await choose(session, self.to, project_id=self.project_id)
        target, moved = place_of(session, self.to), 0
        for row in await rows_of(session, self.project_id):
            if row.place == self.to:
                continue
            left = {"place": row.place, "project_id": str(row.project_id), "path": row.path, "version": row.version}
            made = Made(row.made_by, row.untrusted)
            copy = await _copied(session, place_of(session, row.place), row)
            try:
                kept = await target.save(row.project_id, row.path, copy, None, made)
            finally:
                copy.unlink(missing_ok=True)
            await change_row(session, row.id, kept, made, place=self.to)
            await defer(session, leave_place, **left)
            moved += 1
        said = f'Moved the files of "{of_project.title}", {moved} of them'
        return Done(said, moved, space_id=of_project.space_id, entry=moved > 0)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(project_id=(await example_file(session)).project_id, to=JESS)


async def _copied(session: AsyncSession, place: Place, row: ProjectFile) -> Path:
    staged = files_repo(session).staged()
    held = await place.read(row.project_id, row.path, row.version)

    def copy() -> None:
        try:
            with held.file, staged.open("wb") as out:
                shutil.copyfileobj(held.file, out, 1024 * 1024)
        except BaseException:
            staged.unlink(missing_ok=True)
            raise

    await in_files(copy)
    return staged


@job(name="project_files.leave_place")
async def leave_place(session: AsyncSession, place: str, project_id: str, path: str, version: str) -> None:
    """Remove what moved from where it was, unless it is used there again, or was changed there since."""
    of_project = UUID(project_id)
    await lock_files(session, of_project)
    same = (ProjectFile.project_id == of_project, ProjectFile.place == place, ProjectFile.path == path)
    if (await session.execute(select(exists().where(*same)))).scalar_one():
        return
    try:
        await place_of(session, place).remove(of_project, path, version, Made("jess", untrusted=False))
    except NoSuchProjectFileError, OldVersionError:
        return
