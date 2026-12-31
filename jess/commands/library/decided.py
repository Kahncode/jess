"""
What was decided of a script, beside its text (features §17).

The one space it is for, whether you pinned it, and whether only you change it.
"""

from collections.abc import Collection, Sequence
from typing import Self
from uuid import UUID

from sqlalchemy import ColumnElement, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, Done, execute
from jess.commands.library.recorded import LibraryCommand, record_check, settle
from jess.commands.refused import CommandError, NotFoundError
from jess.commands.spaces import SpaceNotFoundError
from jess.db.library_models import LibraryFile
from jess.db.models import Space
from jess.library.tree import digest_of, is_script, module_of, script_name, script_path, test_of


class ScriptNotFoundError(NotFoundError):
    def __init__(self, name: str) -> None:
        super().__init__(f"There is no script named {name[:64]}")


class LockedError(CommandError):
    """You locked it: only you change it, and no change to it is kept for you either."""

    code = "locked"

    def __init__(self, names: Sequence[str]) -> None:
        super().__init__(f"The user locked {', '.join(names)}: only they change it, in the Brain")


async def refuse_locked(session: AsyncSession, paths: Collection[str]) -> None:
    """For a change of Jess's: a script you locked is only yours to change, and so are its tests."""
    scripts = {script for path in paths if is_script(script := module_of(path))}
    query = select(LibraryFile.path).where(LibraryFile.path.in_(scripts), LibraryFile.locked)
    if locked := sorted((await session.execute(query)).scalars()):
        raise LockedError([script_name(path) for path in locked])


async def kept_as_they_are(session: AsyncSession) -> set[str]:
    """The paths of the scripts you pinned or locked, which the weekly upkeep leaves alone."""
    query = select(LibraryFile.path).where(or_(LibraryFile.pinned, LibraryFile.locked))
    return set((await session.execute(query)).scalars())


async def is_locked(session: AsyncSession, name: str) -> bool:
    """Whether only you change this script, so that nothing mends it for you."""
    query = select(LibraryFile.id).where(LibraryFile.path == script_path(name), LibraryFile.locked)
    return (await session.execute(query)).first() is not None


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


async def script_row(session: AsyncSession, name: str) -> LibraryFile:
    """One in use, or that you added by hand. `ScriptNotFoundError` otherwise."""
    query = select(LibraryFile).where(LibraryFile.path == script_path(name)).execution_options(populate_existing=True)
    if (row := (await session.execute(query)).scalar_one_or_none()) is None:
        raise ScriptNotFoundError(name)
    return row


async def _decide(session: AsyncSession, name: str, **values: object) -> None:
    await session.execute(update(LibraryFile).where(LibraryFile.path == script_path(name)).values(**values))


async def example_script(session: AsyncSession) -> str:
    """The name of one, for the examples of the commands on a script."""
    from jess.commands.library.changing import KeepFiles  # noqa: PLC0415 - which keeps to what was decided

    path = script_path("greet")
    files: dict[str, str | None] = {path: '"""Says hello."""\n', test_of(path): '"""Its tests."""\n'}
    made = (await settle(session)).with_files({each: (text or "").encode() for each, text in files.items()})
    await record_check(session, digest_of(made), passed=True)
    await execute(session, KeepFiles(files=files, summary="add an example"), actor=Actor.JESS)
    return "greet"


class PinScript(LibraryCommand[None]):
    """Pinned, it is in the index that conversations start with, before those that ran more. The upkeep leaves it alone. Only you do."""

    command = "library.pin"
    only_yours = True
    name: str
    pinned: bool

    async def apply(self, session: AsyncSession) -> Done[None]:
        row = await script_row(session, self.name)
        await _decide(session, self.name, pinned=self.pinned)
        return Done(f"{'Pinned' if self.pinned else 'Unpinned'} the script {self.name}", None, row.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(name=await example_script(session), pinned=True)


class LockScript(LibraryCommand[None]):
    """Locked, only you change it, and its tests. Only you do."""

    command = "library.lock"
    only_yours = True
    name: str
    locked: bool

    async def apply(self, session: AsyncSession) -> Done[None]:
        row = await script_row(session, self.name)
        await _decide(session, self.name, locked=self.locked)
        return Done(f"{'Locked' if self.locked else 'Unlocked'} the script {self.name}", None, row.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(name=await example_script(session), locked=True)


class LimitScript(LibraryCommand[None]):
    """For one space alone from now on, or for every one. Only you say so of one that is there."""

    command = "library.limit"
    only_yours = True
    name: str
    space_id: UUID | None

    async def apply(self, session: AsyncSession) -> Done[None]:
        await script_row(session, self.name)
        space = None if self.space_id is None else await session.get(Space, self.space_id)
        if self.space_id is not None and space is None:
            raise SpaceNotFoundError
        await _decide(session, self.name, space_id=self.space_id)
        where = "every space" if space is None else space.name
        return Done(f"The script {self.name} is for {where} from now on", None, self.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.spaces import CreateSpace  # noqa: PLC0415 - for the example alone

        space = await execute(session, CreateSpace(name="Garden"), actor=Actor.YOU)
        return cls(name=await example_script(session), space_id=space.value.id)
