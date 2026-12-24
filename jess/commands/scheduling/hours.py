"""
The hours of a week, with exceptions on dates: a window's, or those of a place or a mode (tech §3.6).

A date with hours of its own has those instead of its weekday's; with none, there is nothing that day. An end at 00:00
is the day's end; hours past midnight are two ranges, one on each day. Bad hours are refused before any command runs,
each with its type in the 422 answer: `time_of_day`, `range_order`, `ranges_overlap`, `date_twice`, `no_hours`.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable
from datetime import date, time
from typing import Annotated, Literal, LiteralString, NoReturn, Self
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator
from pydantic_core import PydanticCustomError
from sqlalchemy import delete, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.scheduling.spans import MIDNIGHT, LocalRange
from jess.db.scheduling_models import OpeningHours, TimeRange, Window
from jess.db.user import require_user

type Owner = Literal["window_id", "opening_hours_id"]


def refuse(error_type: LiteralString, message: LiteralString) -> NoReturn:
    """Refuse a value, with the type the 422 answer gives."""
    raise PydanticCustomError(error_type, message)


def _to_the_minute(value: time) -> time:
    if value.tzinfo is not None or value.second or value.microsecond:
        refuse("time_of_day", "A time of day is hours and minutes, with no time zone")
    return value


def in_order(starts: time, ends: time) -> None:
    if ends != MIDNIGHT and starts >= ends:
        refuse("range_order", "A range ends after it starts, on the same day: past midnight, it is two ranges")


TimeOfDay = Annotated[time, AfterValidator(_to_the_minute)]
# 0 is Monday
Weekday = Annotated[int, Field(ge=0, le=6)]


class HourRange(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    starts: TimeOfDay
    # 00:00: the day's end
    ends: TimeOfDay

    @model_validator(mode="after")
    def _in_order(self) -> Self:
        in_order(self.starts, self.ends)
        return self

    def local(self) -> LocalRange:
        return LocalRange(self.starts, self.ends)


class WeeklyRange(HourRange):
    day: Weekday


def _apart(ranges: Iterable[HourRange]) -> None:
    last: HourRange | None = None
    for each in sorted(ranges, key=lambda one: one.starts):
        if last is not None and (last.ends == MIDNIGHT or each.starts < last.ends):
            refuse("ranges_overlap", "Two ranges of the same day overlap")
        last = each


class DateHours(BaseModel):
    """The hours of one date, in place of its weekday's. No range: nothing that day."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    on: date
    ranges: Annotated[tuple[HourRange, ...], Field(max_length=24)] = ()

    @model_validator(mode="after")
    def _ranges_apart(self) -> Self:
        _apart(self.ranges)
        return self


class Hours(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    weekly: Annotated[tuple[WeeklyRange, ...], Field(max_length=168)] = ()
    dates: Annotated[tuple[DateHours, ...], Field(max_length=1000)] = ()

    @model_validator(mode="after")
    def _whole(self) -> Self:
        if not self.weekly and not any(each.ranges for each in self.dates):
            refuse("no_hours", "Give at least one range")
        for day in range(7):
            _apart(each for each in self.weekly if each.day == day)
        if len({each.on for each in self.dates}) != len(self.dates):
            refuse("date_twice", "A date is given once, with all its ranges")
        return self

    def on(self, day: date, *, usual: bool = False) -> tuple[LocalRange, ...]:
        """The ranges of a day; its weekday's whatever the date with `usual`."""
        if not usual:
            for each in self.dates:
                if each.on == day:
                    return tuple(one.local() for one in each.ranges)
        return tuple(each.local() for each in self.weekly if each.day == day.weekday())


type _Key = tuple[int | None, date | None, time | None, time | None]


def _keys(hours: Hours) -> set[_Key]:
    keys: set[_Key] = {(each.day, None, each.starts, each.ends) for each in hours.weekly}
    for each in hours.dates:
        keys |= {(None, each.on, one.starts, one.ends) for one in each.ranges} or {(None, each.on, None, None)}
    return keys


async def save_hours(session: AsyncSession, owner: Owner, owner_id: UUID, hours: Hours) -> None:
    """
    Write the hours in place of those there are: a range that stays keeps its row.

    Changed hours raise their owner's revision, so an older change of them can't be undone over this one.
    """
    column = getattr(TimeRange, owner)
    rows = (await session.execute(select(TimeRange).where(column == owner_id))).scalars()
    old = {(row.weekday, row.on_date, row.starts, row.ends): row.id for row in rows}
    wanted = _keys(hours)
    if old and old.keys() != wanted:
        table = Window if owner == "window_id" else OpeningHours
        await session.execute(update(table).where(table.id == owner_id).values(revision=table.revision + 1))
    gone = [row_id for key, row_id in old.items() if key not in wanted]
    if gone:
        await session.execute(delete(TimeRange).where(TimeRange.id.in_(gone)))
    user_id = await require_user(session)
    names = ("weekday", "on_date", "starts", "ends")
    added = [
        {"id": uuid.uuid7(), "user_id": user_id, owner: owner_id, **dict(zip(names, key, strict=True))}
        for key in wanted - old.keys()
    ]
    if added:
        await session.execute(insert(TimeRange), added)


async def remove_hours(session: AsyncSession, owner: Owner, owner_id: UUID) -> None:
    await session.execute(delete(TimeRange).where(getattr(TimeRange, owner) == owner_id))


async def read_hours(session: AsyncSession, owner: Owner) -> dict[UUID, Hours]:
    """The hours of every window, or of all that is reached, by its id."""
    column = getattr(TimeRange, owner)
    query = (
        select(TimeRange).where(column.is_not(None)).order_by(TimeRange.weekday, TimeRange.on_date, TimeRange.starts)
    )
    weekly: dict[UUID, list[WeeklyRange]] = defaultdict(list)
    dates: dict[UUID, dict[date, list[HourRange]]] = defaultdict(lambda: defaultdict(list))
    for row in (await session.execute(query)).scalars():
        owner_id = getattr(row, owner)
        if row.on_date is not None:
            ranges = dates[owner_id][row.on_date]
            if row.starts is not None and row.ends is not None:
                ranges.append(HourRange(starts=row.starts, ends=row.ends))
        elif row.weekday is not None and row.starts is not None and row.ends is not None:
            weekly[owner_id].append(WeeklyRange(day=row.weekday, starts=row.starts, ends=row.ends))
    return {
        owner_id: Hours(
            weekly=tuple(weekly.get(owner_id, ())),
            dates=tuple(DateHours(on=on, ranges=tuple(each)) for on, each in dates.get(owner_id, {}).items()),
        )
        for owner_id in {*weekly, *dates}
    }
