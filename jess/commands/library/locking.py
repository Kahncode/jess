"""
The scripts and shared modules you keep as they are (tech §4.6), each with its tests.

Pinned: the weekly upkeep leaves it alone. Locked: nothing of Jess's changes it, a run you asked included. What you do
yourself, by hand or by using a change that waited, is yours to do all the same.
"""

from collections.abc import Collection
from typing import Self

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import CommandError, Done, NotFoundError
from jess.commands.library.recorded import LibraryCommand, settle
from jess.db.library_models import LibraryFile
from jess.library.tree import SHARED, is_module, is_test, module_of


class ScriptLockedError(CommandError):
    status = 403
    code = "locked"

    def __init__(self, path: str) -> None:
        super().__init__(f"The user locked {path}: only they change it")


class NoSuchModuleError(NotFoundError):
    def __init__(self, path: str) -> None:
        super().__init__(f"There is no script or shared module {path[:200]}")


class KeepAsIs(LibraryCommand[None]):
    """Pin or lock a script or a shared module, or neither from now on. Only you do."""

    command = "library.keep_as_is"
    only_yours = True
    path: str
    pinned: bool
    locked: bool

    async def apply(self, session: AsyncSession) -> Done[None]:
        if not is_module(self.path) or is_test(self.path):
            raise NoSuchModuleError(self.path)
        here = LibraryFile.path == self.path, LibraryFile.in_use.is_not(None)
        changed = update(LibraryFile).where(*here).values(pinned=self.pinned, locked=self.locked)
        found = (await session.execute(changed.returning(LibraryFile.space_id))).first()
        if found is None:
            raise NoSuchModuleError(self.path)
        said = " and ".join(word for word, on in (("Pinned", self.pinned), ("locked", self.locked)) if on)
        return Done(f"{said.capitalize() or 'Freed'} {self.path}", None, found[0])

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        # What a new library starts with
        await settle(session)
        return cls(path=f"{SHARED}amounts.py", pinned=True, locked=True)


async def refuse_locked(session: AsyncSession, paths: Collection[str]) -> None:
    query = select(LibraryFile.path).where(LibraryFile.path.in_({module_of(each) for each in paths}))
    locked = query.where(LibraryFile.locked).order_by(LibraryFile.path).limit(1)
    if (path := (await session.execute(locked)).scalar_one_or_none()) is not None:
        raise ScriptLockedError(path)


async def kept_as_they_are(session: AsyncSession) -> set[str]:
    """The paths of the modules you pinned or locked."""
    query = select(LibraryFile.path).where(or_(LibraryFile.pinned, LibraryFile.locked))
    return set((await session.execute(query)).scalars())
