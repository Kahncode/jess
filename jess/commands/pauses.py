"""
Pausing (features §9, Stop): one automation, or a whole space, until a day or until resumed.

A pause until a day lasts until that day starts in the home time zone: paused until Mon 04/01, it runs again on
Monday. What a pause skips is never caught up, and makes no missed card (tech §3.4). A paused space holds its
routines, conditions and follow-ups; reminders you set in it still come.
"""

from datetime import date, datetime, time
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import ColumnElement, and_, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

from jess.commands.layer import Actor, Command, CommandError, Done, execute
from jess.commands.series import clock
from jess.commands.spaces import SpaceNotFoundError
from jess.commands.zones import zone_or_utc
from jess.db.models import Space


class PauseView(BaseModel):
    # None: until resumed
    until: datetime | None
    # What paused it: itself, its space, "Pause Jess here" on its task, or your time off
    by: Literal["itself", "space", "item", "time_off"]


class PauseOverError(CommandError):
    code = "in_the_past"

    def __init__(self) -> None:
        super().__init__("A pause lasts until a day after today")


class NotPausedError(CommandError):
    code = "not_paused"

    def __init__(self, what: str) -> None:
        super().__init__(f"{what[:1].upper()}{what[1:]} isn't paused")


async def pause_values(session: AsyncSession, until: date | None) -> dict[str, object]:
    """The columns of a pause until that day starts at home, or until resumed. A day not after today is refused."""
    if until is None:
        return {"paused": True, "paused_until": None}
    home = await zone_or_utc(session)
    if until <= clock.now().astimezone(home).date():
        raise PauseOverError
    return {"paused": True, "paused_until": datetime.combine(until, time(), home)}


RESUMED: dict[str, object] = {"paused": False, "paused_until": None}
_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


async def day(session: AsyncSession, at: datetime) -> str:
    """The day at home: "Mon 04/01"."""
    local = at.astimezone(await zone_or_utc(session))
    return f"{_DAYS[local.weekday()]} {local:%d/%m}"


async def day_and_time(session: AsyncSession, at: datetime) -> str:
    """The day and time at home: "Sat 19/12 10:00"."""
    local = at.astimezone(await zone_or_utc(session))
    return f"{_DAYS[local.weekday()]} {local:%d/%m %H:%M}"


async def until_words(session: AsyncSession, until: datetime | None) -> str:
    """How long a pause lasts, as said: "until Mon 04/01", or "until you resume it"."""
    return "until you resume it" if until is None else f"until {await day(session, until)}"


def pause_covers(
    paused: InstrumentedAttribute[bool], until: InstrumentedAttribute[datetime | None], at: datetime
) -> ColumnElement[bool]:
    """In SQL: the pause of these columns holds this moment."""
    return and_(paused, or_(until.is_(None), until > at))


def is_paused(paused: bool, until: datetime | None) -> bool:  # noqa: FBT001 - a row's two columns
    return paused and (until is None or until > clock.now())


class PauseSpace(Command[None]):
    """Pause a whole space: its routines, conditions and follow-ups, until a day or until resumed."""

    command = "spaces.pause"
    space_id: UUID
    # None: until resumed
    until: date | None = None

    async def apply(self, session: AsyncSession) -> Done[None]:
        values = await pause_values(session, self.until)
        statement = update(Space).where(Space.id == self.space_id).values(**values).returning(Space)
        space = (await session.execute(statement)).scalar_one_or_none()
        if space is None:
            raise SpaceNotFoundError
        words = await until_words(session, space.paused_until)
        return Done(f"{space.name} is paused {words}. Your reminders still come.", None, space_id=space.id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.items.create import example_space  # noqa: PLC0415 - items import the time engine

        return cls(space_id=await example_space(session))


class ResumeSpace(Command[None]):
    command = "spaces.resume"
    space_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        query = select(Space).where(Space.id == self.space_id).with_for_update()
        space = (await session.execute(query)).scalar_one_or_none()
        if space is None:
            raise SpaceNotFoundError
        if not is_paused(space.paused, space.paused_until):
            raise NotPausedError(space.name)
        await session.execute(update(Space).where(Space.id == space.id).values(**RESUMED))
        return Done(f"Resumed {space.name}", None, space_id=space.id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        paused = await PauseSpace.example(session)
        await execute(session, paused, actor=Actor.YOU)
        return cls(space_id=paused.space_id)
