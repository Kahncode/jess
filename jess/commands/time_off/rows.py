"""The rows of `time_off`: each space an event makes you off in, and when, as its event says."""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Self
from uuid import UUID, uuid7

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import NotFoundError
from jess.db.calendar_models import CalendarEventRow
from jess.db.models import Space
from jess.db.time_off_models import TimeOff
from jess.db.user import require_user


class NoSuchSpaceError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such space")


@dataclass(frozen=True)
class When:
    """At times, or on whole days, `ends_on` the day after the last one."""

    starts_at: datetime | None = None
    ends_at: datetime | None = None
    starts_on: date | None = None
    ends_on: date | None = None

    @classmethod
    def of(cls, row: CalendarEventRow | TimeOff) -> Self:
        return cls(row.starts_at, row.ends_at, row.starts_on, row.ends_on)

    @property
    def values(self) -> dict[str, Any]:
        return {name: getattr(self, name) for name in ("starts_at", "ends_at", "starts_on", "ends_on")}


async def tie(  # noqa: PLR0913, PLR0917 - what a row says
    session: AsyncSession, spaces: Collection[UUID], calendar_id: str, event_id: str, when: When, description: str = ""
) -> None:
    """In a command: the event makes you off in these spaces. In one it already does, the row stays as it is, but one that had ended."""
    user_id = await require_user(session)
    known = set((await session.execute(select(Space.id).where(Space.id.in_(spaces)))).scalars())
    if not known or known != set(spaces):
        raise NoSuchSpaceError
    for space_id in sorted(known):
        values = {"id": uuid7(), "user_id": user_id, "space_id": space_id, "description": description} | when.values
        row = insert(TimeOff).values(calendar_id=calendar_id, event_id=event_id, **values)
        goes_on = {"ended_at": None} | when.values
        over = TimeOff.ended_at.is_not(None)
        known = ["user_id", "calendar_id", "event_id", "space_id"]
        await session.execute(row.on_conflict_do_update(index_elements=known, set_=goes_on, where=over))


async def off_in(session: AsyncSession, spaces: Collection[UUID]) -> str:
    """The spaces as a summary names them: "in Personal and Work"."""
    query = select(Space.name).where(Space.id.in_(spaces)).order_by(Space.name)
    return "in " + " and ".join((await session.execute(query)).scalars())


async def end(session: AsyncSession, ids: Collection[UUID]) -> None:
    """In a command."""
    await session.execute(delete(TimeOff).where(TimeOff.id.in_(ids)))
