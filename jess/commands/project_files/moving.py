"""
A project's files, from the places they are in to another (features §15): all that the other can have, or none.

Each is copied first, then the rows change, in one transaction: should anything fail, the copies are taken back and
nothing moved. Only once that is committed does a job remove them from where they were, and it is tried until it is
done. Their earlier versions stay in the history of the place they left, or go with them when it keeps none. What can't
be moved, a file or a version, is said, and stays.
"""

import asyncio
import shutil
from pathlib import Path
from typing import Self
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Command, Done
from jess.commands.project_files.choosing import choose
from jess.commands.project_files.commands import example_file
from jess.commands.project_files.in_jess import files_repo, in_files
from jess.commands.project_files.places import (
    JESS,
    PLACES,
    BadPathError,
    CantKeepError,
    Kept,
    Made,
    NoSuchProjectFileError,
    OldVersionError,
    PathTakenError,
    Place,
    PlaceName,
    place_of,
)
from jess.commands.project_files.rows import change_row, lock_files, rows_of, settle
from jess.db.project_file_models import ProjectFile
from jess.jobs import defer, job


class NotMoved(BaseModel):
    path: str
    why: str


class MovedFiles(BaseModel):
    moved: int
    # Those the other place can't have: they stay where they are, and are still the project's
    stay: list[NotMoved]
    # Moved as they are now, without some earlier versions: the file they are of is still where it was too
    not_whole: list[NotMoved]
    # Where the earlier versions of those that moved are. None: they moved too
    history_in: str | None


class MoveProjectFiles(Command[MovedFiles]):
    """The project keeps its files there from now on. Moved back by moving again, never by an undo."""

    command = "project_files.move"
    final = True
    project_id: UUID
    to: PlaceName

    async def prepare(self, session: AsyncSession) -> None:
        await settle(session, self.project_id)

    async def apply(self, session: AsyncSession) -> Done[MovedFiles]:
        of_project = await lock_files(session, self.project_id)
        await choose(session, self.to, project_id=self.project_id)
        places = {name: place_of(session, name) for name in PLACES}
        done = MovedFiles(moved=0, stay=[], not_whole=[], history_in=None)
        for row in await rows_of(session, self.project_id):
            if row.place == self.to:
                continue
            left = {"place": row.place, "project_id": str(row.project_id), "path": row.path, "version": row.version}
            source, made = places[row.place], Made(row.made_by, row.untrusted)
            try:
                kept, lost = await _moved(session, source, places[self.to], row)
            except (CantKeepError, BadPathError, PathTakenError) as error:
                done.stay.append(NotMoved(path=row.path, why=str(error)))
                continue
            await change_row(session, row.id, kept, made, place=self.to)
            done.moved += 1
            if source.keeps_removed:
                done.history_in = source.name
            if lost:
                done.not_whole.append(NotMoved(path=left["path"], why=_LOST.format(count=lost)))
            else:
                await defer(session, leave_place, **left)
        said = f'Moved the files of "{of_project.title}", {done.moved} of them'
        if done.stay:
            said += f". {len(done.stay)} can't be moved and stay where they are"
        return Done(said, done, space_id=of_project.space_id, entry=done.moved > 0)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(project_id=(await example_file(session)).project_id, to=JESS)


_LOST = "Earlier versions I couldn't read: {count}. The file is still where it was too"


async def _moved(session: AsyncSession, source: Place, target: Place, row: ProjectFile) -> tuple[Kept, int]:
    """
    The file in the other place, and how many of its versions couldn't be read.

    Each version goes with it from a place that won't keep them, the oldest first. The last is read before any is saved.
    """
    await source.check_leaves(row.project_id, row.path)
    last = await _copied(session, source, row, row.version)
    earlier = [] if source.keeps_removed else list(reversed(await source.versions(row.project_id, row.path)))[:-1]
    kept, lost = None, 0
    try:
        for version in earlier:
            try:
                copy = await _copied(session, source, row, version.id)
            except NoSuchProjectFileError, CantKeepError:
                lost += 1
                continue
            kept = await _saved(target, row, copy, kept, version.made)
        return await _saved(target, row, last, kept, Made(row.made_by, row.untrusted)), lost
    finally:
        await asyncio.to_thread(last.unlink, missing_ok=True)


async def _saved(target: Place, row: ProjectFile, copy: Path, before: Kept | None, made: Made) -> Kept:
    try:
        return await target.save(row.project_id, row.path, copy, before.version if before else None, made)
    finally:
        await asyncio.to_thread(copy.unlink, missing_ok=True)


async def _copied(session: AsyncSession, place: Place, row: ProjectFile, version: str) -> Path:
    staged = files_repo(session).staged()
    held = await place.read(row.project_id, row.path, version)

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
