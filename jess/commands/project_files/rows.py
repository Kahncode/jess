"""
What Jess knows of each project's files (`project_files`), kept in step with their places.

`settle` first: what you changed there by hand, such as a file put in the folder, is recorded as yours, in a change set
of its own. A file's undo is its row's: `put_back` then has the place follow it.
"""

import uuid
from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import delete, func, insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.changes import RecordedChange
from jess.commands.items.common import Preset
from jess.commands.layer import Actor, ChangeSetRow, NotFoundError, recording
from jess.commands.project_files.choosing import place_for
from jess.commands.project_files.in_jess import files_repo, in_files
from jess.commands.project_files.places import JESS, Kept, Made, NoSuchProjectFileError, place_of
from jess.db.models import Item
from jess.db.pause import refuse_while_read_only
from jess.db.project_file_models import ProjectFile
from jess.db.user import require_user

_YOURS = Made("you", untrusted=True)


class NoSuchProjectError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such project")


async def lock_files(session: AsyncSession, project_id: UUID) -> Item:
    """The project, whose files are this transaction's until it ends."""
    await refuse_while_read_only(session)
    lock = text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))")
    await session.execute(lock, {"key": f"project_files:{project_id}"})
    return await project(session, project_id)


async def project(session: AsyncSession, project_id: UUID) -> Item:
    found = await session.get(Item, project_id)
    if found is None or found.preset != Preset.PROJECT:
        raise NoSuchProjectError
    return found


async def rows_of(session: AsyncSession, project_id: UUID) -> list[ProjectFile]:
    query = select(ProjectFile).where(ProjectFile.project_id == project_id).order_by(ProjectFile.path, ProjectFile.id)
    return list((await session.execute(query.execution_options(populate_existing=True))).scalars())


async def find_row(session: AsyncSession, file_id: UUID) -> ProjectFile:
    query = select(ProjectFile).where(ProjectFile.id == file_id).execution_options(populate_existing=True)
    if (row := (await session.execute(query)).scalar_one_or_none()) is None:
        raise NoSuchProjectFileError
    return row


async def add_row(session: AsyncSession, project_id: UUID, place: str, kept: Kept, made: Made) -> ProjectFile:
    values = {"id": uuid.uuid7(), "user_id": await require_user(session), "project_id": project_id, "place": place}
    statement = insert(ProjectFile).values(**values, **_as_kept(kept, made)).returning(ProjectFile)
    return (await session.execute(statement)).scalar_one()


async def change_row(session: AsyncSession, file_id: UUID, kept: Kept, made: Made, place: str | None = None) -> None:
    values = _as_kept(kept, made) | {"changed_at": func.now()} | ({} if place is None else {"place": place})
    await session.execute(update(ProjectFile).where(ProjectFile.id == file_id).values(**values))


def _as_kept(kept: Kept, made: Made) -> dict[str, object]:
    of_file = {"path": kept.path, "version": kept.version, "size_bytes": kept.size}
    return of_file | {"made_by": made.by, "untrusted": made.untrusted}


async def settle(session: AsyncSession, project_id: UUID, only: str | None = None) -> None:
    """
    Record what its places have that Jess didn't, as yours unless Jess made it by an effect. Its files are this transaction's from now on.

    `only`: in this place alone.
    """
    of_project = await lock_files(session, project_id)
    rows = await rows_of(session, project_id)
    row = ChangeSetRow(Actor.YOU, f'Outside edit: files of "{of_project.title}"', of_run=False)
    row.space_id = of_project.space_id
    async with recording(session, row):
        for name in {await place_for(session, of_project), *(each.place for each in rows)}:
            if only not in {None, name}:
                continue
            known = {each.path: each for each in rows if each.place == name}
            versions = {path: each.version for path, each in known.items()}
            here = {each.path: each for each in await place_of(session, name).files(project_id, versions)}
            elsewhere = {each.path for each in rows if each.place != name}
            for path, kept in here.items():
                if path in elsewhere and path not in known:
                    # What it was before it moved, or another of the same name: the project has one of each
                    continue
                if (was := known.get(path)) is None:
                    await add_row(session, project_id, name, kept, kept.made or _YOURS)
                elif was.version != kept.version:
                    await change_row(session, was.id, kept, kept.made or _YOURS)
            gone = [each.id for path, each in known.items() if path not in here]
            await session.execute(delete(ProjectFile).where(ProjectFile.id.in_(gone)))


async def settle_all(session: AsyncSession) -> None:
    """Each night, before the backup: every project that has files in Jess, or a folder there."""
    repo = files_repo(session)
    await in_files(repo.clear_staged)
    folders = await in_files(lambda: {each.name for each in (repo.root / "files").glob("*") if each.is_dir()})
    projects = select(Item.id).where(Item.preset == Preset.PROJECT)
    for project_id in (await session.execute(projects.order_by(Item.id))).scalars().all():
        if str(project_id) in folders or any(each.place == JESS for each in await rows_of(session, project_id)):
            await settle(session, project_id, only=JESS)


def _of_files(changes: Sequence[RecordedChange]) -> list[RecordedChange]:
    return [each for each in changes if each.table_name == ProjectFile.__tablename__]


def wrote(changes: Sequence[RecordedChange]) -> bool:
    return bool(_of_files(changes))


async def settle_changed(session: AsyncSession, changes: Sequence[RecordedChange]) -> None:
    """The projects of the files that these changed: a row that was removed says its own."""
    of_files = _of_files(changes)
    there = select(ProjectFile.project_id).where(ProjectFile.id.in_([each.row_id for each in of_files]))
    projects = set((await session.execute(there)).scalars())
    projects |= {UUID(each.before["project_id"]) for each in of_files if each.before and each.after is None}
    for project_id in sorted(projects):
        await settle(session, project_id)


async def put_back(session: AsyncSession, changes: Sequence[RecordedChange], summary: str) -> None:
    """After an undo restored the rows: each file is again the version its row names, or gone with it."""
    for change in _of_files(changes):
        after = change.after or {}
        if change.before is None:
            place, project_id = place_of(session, after["place"]), UUID(after["project_id"])
            await place.put_back(project_id, after["path"], None, Made("you", untrusted=False), summary)
            continue
        row = await find_row(session, change.row_id)
        kept = Kept(row.path, row.version, row.size_bytes)
        # A change holds only what it changed
        gone = after["path"] if after.get("path", row.path) != row.path else None
        made = Made(row.made_by, row.untrusted)
        await place_of(session, row.place).put_back(row.project_id, gone, kept, made, summary)
