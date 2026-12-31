"""
What the upkeep looked at already (tech §4.6): each version of a script or a skill, once.

Every version stays noted, not the last alone: one that an Undo brings back isn't changed again the next week.
"""

from collections.abc import Collection, Mapping
from enum import StrEnum
from uuid import uuid7

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.library_models import LibraryLook
from jess.db.user import require_user


class Looked(StrEnum):
    """Stored: never rename one."""

    SCRIPT = "script"
    SKILL = "skill"


async def not_looked_at(session: AsyncSession, kind: Looked, now: Mapping[str, str]) -> set[str]:
    """Those never looked at as they are `now`, by their digests."""
    query = select(LibraryLook.name, LibraryLook.digest).where(LibraryLook.kind == kind)
    seen = {(name, digest) for name, digest in (await session.execute(query)).all()}
    return {name for name, digest in now.items() if (name, digest) not in seen}


async def note_looked_at(
    session: AsyncSession, kind: Looked, digests: Mapping[str, str], names: Collection[str] | None = None
) -> None:
    """`names`: those alone, among the `digests`."""
    user_id = await require_user(session)
    wanted = {name: digest for name, digest in digests.items() if names is None or name in names}
    rows = [
        {"id": uuid7(), "user_id": user_id, "kind": kind, "name": name, "digest": digest}
        for name, digest in wanted.items()
    ]
    if rows:
        await session.execute(insert(LibraryLook).values(rows).on_conflict_do_nothing())
