"""
The library's files and the rows that record them, kept together as the brain's are (tech §4.6).

- `settle`: the library starts here, and what you changed in its folder by hand is committed and recorded as yours. It
  isn't in use for that: `jess.commands.library.changing` has it checked.
- `write_files`: a change, in its rows, its files and one commit. Refused unless the whole library it makes passed.
- `put_back`: the files follow the rows an undo restored.

One transaction at a time changes the library: each holds its lock until it ends.
"""

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any
from uuid import UUID, uuid7

from sqlalchemy import ColumnElement, delete, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.files import changing, version_of
from jess.commands.changes import RecordedChange
from jess.commands.layer import Actor, ChangeSetRow, Command, recording
from jess.commands.library.files import LibraryFiles, in_files, library_files
from jess.commands.refused import CommandError
from jess.db.library_models import LibraryCheck, LibraryFile
from jess.db.pause import refuse_while_read_only
from jess.db.user import require_user
from jess.library.checks import Described
from jess.library.described import description_of
from jess.library.graph import users_of
from jess.library.tree import LOCK, PROJECT, digest_of, is_library_file, is_script, seed, units

OUTSIDE_EDIT = "outside edit"
_STARTED = "Started the script library"


class NotCheckedError(CommandError):
    """The library it would make never passed its checks: nothing changed, and nothing of it runs."""

    code = "not_checked"

    def __init__(self) -> None:
        super().__init__("This hasn't passed its checks, so it isn't used")


class UsedSinceError(CommandError):
    code = "conflicts"

    def __init__(self, users: Sequence[str]) -> None:
        super().__init__(f"This can't be undone: {', '.join(users)} depends on it since")


@dataclass(frozen=True)
class Library:
    # What runs: the last version of each file that passed
    in_use: dict[str, bytes]
    # Changed by hand and not checked yet, None for a file that was deleted
    edits: dict[str, bytes | None] = field(default_factory=dict)
    # By their paths: why a change by hand isn't in use
    problems: dict[str, str] = field(default_factory=dict)
    # What you see in `skills/`, in use or not
    folder: Mapping[str, bytes] = field(default_factory=dict)

    @property
    def digest(self) -> str:
        return digest_of(self.in_use)

    def version(self, path: str) -> str | None:
        """What a change to the file is made on: the version in use, or your own, when none ever was."""
        return version_of(self.in_use.get(path, self.folder.get(path)))

    def seen(self, path: str) -> tuple[str | None, str | None]:
        """What a run that reads the file has seen of it: what a change is made on, and what is in the folder."""
        return self.version(path), version_of(self.folder.get(path))

    def with_files(self, files: Mapping[str, bytes | None]) -> dict[str, bytes]:
        together = {**self.in_use, **files}
        return {path: content for path, content in sorted(together.items()) if content is not None}


class LibraryCommand[T](Command[T]):
    """A command on the library: what you changed by hand is committed first, as your own change."""

    async def prepare(self, session: AsyncSession) -> None:
        await settle(session)


async def is_started(session: AsyncSession) -> bool:
    return (await session.execute(select(LibraryFile.id).limit(1))).first() is not None


async def settle(session: AsyncSession) -> Library:
    """The library as it is now, which is this transaction's from now on."""
    await refuse_while_read_only(session)
    lock = text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))")
    await session.execute(lock, {"key": f"library:{await require_user(session)}"})
    files = library_files(session)
    if not await is_started(session):
        await _start(session, files)
    rows = await _rows(session)
    folder = await in_files(files.pages)
    now = {path: version_of(content) for path, content in folder.items()}
    edited = sorted(path for path in rows.keys() | now.keys() if now.get(path) != _in_folder(rows.get(path)))
    if edited:
        names = ", ".join(edited[:3]) + (f" and {len(edited) - 3} more" if len(edited) > 3 else "")  # noqa: PLR2004
        async with recording(session, ChangeSetRow(Actor.YOU, f"Changed by hand: {names}", of_run=False)):
            for path in edited:
                await _note_edit(session, path, rows.get(path), now.get(path))
            await in_files(lambda: _commit(files, [*edited], folder))
    return await _read(session, files, folder)


def _commit(files: LibraryFiles, edited: Sequence[str], folder: Mapping[str, bytes]) -> None:
    # After a restore, a file may be in no commit and not in the folder: git has nothing to do with it
    known = folder.keys() | files.repo.committed(files.area).keys()
    if within := [path for path in edited if path in known]:
        files.repo.commit(files.area, OUTSIDE_EDIT, within=within)


async def _start(session: AsyncSession, files: LibraryFiles) -> None:
    """What a new instance starts with. A file you had there already stays, as a change of yours."""
    fresh, there = seed(), await in_files(files.pages)
    async with recording(session, ChangeSetRow(Actor.SYSTEM, _STARTED, of_run=False)):
        for path, content in fresh.items():
            version = version_of(content)
            described = {"description": description_of(content)} if path.startswith("library/s") else {}
            await _write_row(session, path, {"in_use": version, "in_folder": version, **described})
        # Jess's own checks ran on it
        await record_check(session, digest_of(fresh), passed=True)
        changes = {path: (None, content) for path, content in fresh.items() if path not in there}
        if changes:
            await in_files(changing(session, files, changes, "start the library"))


async def _rows(session: AsyncSession) -> dict[str, LibraryFile]:
    rows = (await session.execute(select(LibraryFile).execution_options(populate_existing=True))).scalars()
    return {row.path: row for row in rows}


def _in_folder(row: LibraryFile | None) -> str | None:
    return None if row is None else row.in_folder


async def _note_edit(session: AsyncSession, path: str, row: LibraryFile | None, version: str | None) -> None:
    if row is not None and row.in_use is None and version is None:
        await session.execute(delete(LibraryFile).where(LibraryFile.path == path))
        return
    await _write_row(session, path, {"in_folder": version, "problem": None})


async def _write_row(session: AsyncSession, path: str, values: Mapping[str, Any]) -> None:
    changed = update(LibraryFile).where(LibraryFile.path == path).values(**values).returning(LibraryFile.id)
    if (await session.execute(changed)).first() is None:
        new = {"id": uuid7(), "user_id": await require_user(session), "path": path, **values}
        await session.execute(insert(LibraryFile).values(new))


async def _read(session: AsyncSession, files: LibraryFiles, folder: Mapping[str, bytes]) -> Library:
    rows = await _rows(session)
    wanted = {path: row.in_use for path, row in rows.items() if row.in_use is not None}
    # After a restore, the database may be newer than the files: what no commit holds isn't in use any more
    held = await in_files(lambda: files.repo.contents(list(wanted.values())))
    in_use = {path: held[version] for path, version in sorted(wanted.items()) if version in held}
    differs = [row for row in rows.values() if row.in_folder != row.in_use or row.path not in in_use]
    library = Library(in_use, {row.path: folder.get(row.path) for row in differs}, {}, folder)
    problems = {row.path: row.problem for row in differs if row.problem is not None}
    # What failed on another version than the one in use now may pass on this one: it is checked again
    known = {
        path for unit in units(library.edits) if await _known_to_fail(session, library, unit, problems) for path in unit
    }
    return replace(
        library,
        edits={path: content for path, content in library.edits.items() if path not in known},
        problems={path: problem for path, problem in problems.items() if path in known},
    )


async def _known_to_fail(
    session: AsyncSession, library: Library, unit: Sequence[str], problems: Collection[str]
) -> bool:
    if not all(path in problems for path in unit):
        return False
    tried = digest_of(library.with_files({path: library.edits[path] for path in unit}))
    query = select(LibraryCheck.passed).where(LibraryCheck.digest == tried)
    return (await session.execute(query)).scalar_one_or_none() is False


async def record_check(session: AsyncSession, digest: str, *, passed: bool) -> None:
    new = insert(LibraryCheck).values(id=uuid7(), user_id=await require_user(session), digest=digest, passed=passed)
    said = new.on_conflict_do_update(index_elements=["user_id", "digest"], set_={"passed": passed})
    await session.execute(said)


async def has_passed(session: AsyncSession, digest: str) -> bool:
    query = select(LibraryCheck.passed).where(LibraryCheck.digest == digest)
    return (await session.execute(query)).scalar_one_or_none() is True


async def write_files(
    session: AsyncSession,
    files: Mapping[str, bytes | None],
    scripts: Mapping[str, Described],
    summary: str,
) -> None:
    """
    The library with these files, from now on: None is one that goes. One commit, `script: <summary>`.

    `scripts`: what the checks read of them.
    """
    ours = library_files(session)
    folder = await in_files(ours.pages)
    library = await _read(session, ours, folder)
    if not await has_passed(session, digest_of(library.with_files(files))):
        raise NotCheckedError
    for path, content in sorted(files.items()):
        if content is None:
            await session.execute(delete(LibraryFile).where(LibraryFile.path == path))
            continue
        version = version_of(content)
        values: dict[str, Any] = {"in_use": version, "in_folder": version, "problem": None}
        if path.startswith("library/s"):
            values["description"] = description_of(content)
        await _write_row(session, path, values)
    for path, said in scripts.items():
        await session.execute(update(LibraryFile).where(LibraryFile.path == path).values(**said.model_dump()))
    changes = {path: (folder.get(path), content) for path, content in files.items() if folder.get(path) != content}
    if changes:
        await in_files(changing(session, ours, changes, summary))


def _to_limit(paths: Collection[str], space_id: UUID) -> ColumnElement[bool]:
    scripts = LibraryFile.path.in_([path for path in paths if is_script(path)])
    return scripts & LibraryFile.space_id.is_distinct_from(space_id)


async def not_limited(session: AsyncSession, paths: Collection[str], space_id: UUID | None) -> list[str]:
    """The scripts there are among these that `limit` would change."""
    if space_id is None:
        return []
    query = select(LibraryFile.path).where(_to_limit(paths, space_id)).order_by(LibraryFile.path)
    return list((await session.execute(query)).scalars())


async def limit(session: AsyncSession, paths: Collection[str], space_id: UUID | None) -> None:
    """The scripts among these are for that space alone. None: they stay as they are."""
    if space_id is not None:
        await session.execute(update(LibraryFile).where(_to_limit(paths, space_id)).values(space_id=space_id))


async def note_problem(session: AsyncSession, paths: Sequence[str], problem: str, tried: str) -> None:
    """
    Your changes by hand that didn't pass: kept in the folder, and not in use.

    `tried`: the digest of the library they would make. They are checked again once they would make another.
    """
    await record_check(session, tried, passed=False)
    async with recording(session, ChangeSetRow(Actor.SYSTEM, f"Not in use: {', '.join(paths)}", of_run=False)):
        differs = LibraryFile.in_use.is_distinct_from(LibraryFile.in_folder)
        kept = update(LibraryFile).where(LibraryFile.path.in_(paths), differs)
        await session.execute(kept.values(problem=problem))


def wrote(changes: Sequence[RecordedChange]) -> bool:
    return any(change.table_name == LibraryFile.__tablename__ for change in changes)


async def put_back(session: AsyncSession, changes: Sequence[RecordedChange], summary: str) -> None:
    """After an undo restored the rows: each file is again the version its row names, in one commit."""
    ids = [change.row_id for change in changes if change.table_name == LibraryFile.__tablename__]
    named = {
        str(values["path"])
        for each in changes
        if each.row_id in ids
        for values in (each.before, each.after)
        if values and "path" in values
    }
    rows = await _rows(session)
    paths = sorted(named | {path for path, row in rows.items() if row.id in ids})
    files = library_files(session)
    folder = await in_files(files.pages)
    held = await in_files(lambda: files.repo.contents([row.in_folder for row in rows.values() if row.in_folder]))
    now = {path: held.get(rows[path].in_folder or "") if path in rows else None for path in paths}
    library = await _read(session, files, folder)
    if not await has_passed(session, library.digest):
        # What was written since may stand on it. The settings hold for all, and the next use checks them again
        undone = {path for path in paths if path not in {PROJECT, LOCK} and is_library_file(path)}
        if since := sorted(users_of(undone, library.in_use) - undone):
            raise UsedSinceError(since)
    wrong = {path: (folder.get(path), content) for path, content in now.items() if folder.get(path) != content}
    if wrong:
        await in_files(changing(session, files, wrong, summary))
