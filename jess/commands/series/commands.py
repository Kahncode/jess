"""
Setting, changing and stopping how an item repeats (features §3, tech §3.2), each one change set with undo.

- **Set or change:** an item repeats on a schedule, or some time after it was last done. Changing it replaces the open
  occurrences still to come; those that came and are still open stay, with every past one.
- **Stop:** the item repeats no more. Its open occurrences go; the ones done, missed or skipped stay as its history.
"""

import uuid
from datetime import date, datetime, time
from itertools import islice
from typing import Annotated, Any, Literal, Self
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import delete, func, insert, not_, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import ItemClosedError, Status, get_item, quoted
from jess.commands.items.create import example_item
from jess.commands.layer import Actor, Command, CommandError, Done, execute
from jess.commands.series import clock
from jess.commands.series.engine import (
    IfMissed,
    Kind,
    OccurrenceStatus,
    ZoneMode,
    active_series,
    add_occurrence,
    home_zone,
    open_after,
    passed,
    top_up,
    zone_of,
)
from jess.commands.series.rules import Unit, after_done, check_rule, dates
from jess.commands.series.views import Repeating, repeating
from jess.commands.settings import TimeZone
from jess.db.models import Item
from jess.db.series_models import Occurrence, Series
from jess.db.user import require_user

# How many of its next dates a schedule says back before it is saved
DATES_SAID = 2
Rule = Annotated[str, AfterValidator(check_rule)]


class NotRepeatingError(CommandError):
    code = "not_repeating"

    def __init__(self, title: str) -> None:
        super().__init__(f"{quoted(title)} doesn't repeat")


class _Zone(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    # The local time of day; none: sometime that day
    at: time | None = None
    zone_mode: ZoneMode = ZoneMode.FOLLOWS_ME
    # The zone of a fixed series, and only of one
    time_zone: TimeZone | None = None

    @model_validator(mode="after")
    def _zone_given_when_fixed(self) -> Self:
        if (self.zone_mode == ZoneMode.FIXED) != (self.time_zone is not None):
            msg = "A fixed series has a time zone of its own, and only a fixed one"
            raise ValueError(msg)
        return self

    async def zone(self, session: AsyncSession) -> ZoneInfo:
        return ZoneInfo(self.time_zone) if self.time_zone else await home_zone(session)


class OnSchedule(_Zone):
    """On a schedule: an RRULE such as `FREQ=YEARLY;INTERVAL=2` from a date. Doing one late doesn't move the next."""

    kind: Literal[Kind.SCHEDULE] = Kind.SCHEDULE
    rule: Rule
    starts_on: date
    if_missed: IfMissed = IfMissed.STILL_NEEDED


class AfterDone(_Zone):
    """After it was last done: every so many days, weeks, months or years, counted from the day it was done."""

    kind: Literal[Kind.AFTER_DONE] = Kind.AFTER_DONE
    every: Annotated[int, Field(ge=1, le=1000)]
    unit: Unit
    # When it was last done, if ever: the first one is due that long after; none, the first is due today
    last_done_on: date | None = None


type Repeat = Annotated[OnSchedule | AfterDone, Field(discriminator="kind")]


async def _last_done_on(session: AsyncSession, item_id: UUID, zone: ZoneInfo) -> date | None:
    query = (
        select(func.max(Occurrence.done_at))
        .join(Series, Series.id == Occurrence.series_id)
        .where(Series.item_id == item_id, Occurrence.status == OccurrenceStatus.DONE)
    )
    done_at: datetime | None = (await session.execute(query)).scalar_one()
    return None if done_at is None else done_at.astimezone(zone).date()


async def _columns(session: AsyncSession, item_id: UUID, repeat: OnSchedule | AfterDone) -> dict[str, Any]:
    zone = await repeat.zone(session)
    columns: dict[str, Any] = {
        "kind": repeat.kind,
        "at": repeat.at,
        "zone_mode": repeat.zone_mode,
        "time_zone": repeat.time_zone,
        "rule": None,
        "if_missed": None,
        "every": None,
        "unit": None,
    }
    if isinstance(repeat, OnSchedule):
        return columns | {"rule": repeat.rule, "if_missed": repeat.if_missed, "starts_on": repeat.starts_on}
    last = repeat.last_done_on or await _last_done_on(session, item_id, zone)
    first = clock.now().astimezone(zone).date() if last is None else after_done(last, repeat.every, repeat.unit)
    return columns | {"every": repeat.every, "unit": repeat.unit, "starts_on": first}


async def _first_occurrences(session: AsyncSession, series: Series, now: datetime) -> None:
    if series.kind == Kind.SCHEDULE:
        await top_up(session, series, now, fresh=True)
        return
    still_open = select(Occurrence.id).where(
        Occurrence.series_id == series.id, Occurrence.status == OccurrenceStatus.OPEN
    )
    if (await session.execute(still_open.limit(1))).first() is None:
        await add_occurrence(session, series, series.starts_on, await zone_of(session, series))


async def dates_ahead(session: AsyncSession, item_id: UUID, repeat: OnSchedule) -> list[date]:
    """The next dates the item would come on, said back before it is set to repeat so: none once the rule has ended."""
    zone, now = await repeat.zone(session), clock.now()
    gone: set[date] = set()
    if (series := await active_series(session, item_id)) is not None:
        # Kept when it is set again, so not created again at the new time: done or skipped early, moved to before now,
        # or open and past its own time
        query = select(Occurrence.scheduled_on).where(
            Occurrence.series_id == series.id,
            not_(open_after(series.id, now)),
            or_(
                Occurrence.status != OccurrenceStatus.OPEN,
                Occurrence.due_on != Occurrence.scheduled_on,
                Occurrence.due_time.is_not(None),
            ),
        )
        gone = set((await session.execute(query)).scalars())
    coming = dates(repeat.rule, repeat.starts_on)
    return list(
        islice((day for day in coming if day not in gone and not passed(day, repeat.at, zone, now)), DATES_SAID)
    )


async def _repeatable(session: AsyncSession, item_id: UUID) -> Item:
    item = await get_item(session, item_id, lock=True)
    if item.status in {Status.DONE, Status.DROPPED}:
        raise ItemClosedError(item)
    return item


class SetRepeat(Command[Repeating]):
    """Make an item repeat, or change how it does. Its value: the series and its occurrences."""

    command = "series.set"
    item_id: UUID
    repeat: Repeat

    async def apply(self, session: AsyncSession) -> Done[Repeating]:
        item = await _repeatable(session, self.item_id)
        now = clock.now()
        columns = await _columns(session, item.id, self.repeat)
        series = await active_series(session, item.id, lock=True)
        if series is None:
            values = {"id": uuid.uuid7(), "user_id": await require_user(session), "item_id": item.id}
            await session.execute(insert(Series).values(**values, **columns))
            summary = f"{quoted(item.title)} repeats"
        else:
            await session.execute(update(Series).where(Series.id == series.id).values(**columns))
            await session.execute(delete(Occurrence).where(open_after(series.id, now)))
            summary = f"Changed how {quoted(item.title)} repeats"
        series = await active_series(session, item.id)
        assert series is not None  # noqa: S101 - written above
        await _first_occurrences(session, series, now)
        return Done(summary, await repeating(session, item.id), space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        item = await example_item(session, "Water the plants")
        return cls(
            item_id=item.id,
            repeat=OnSchedule(
                rule="FREQ=WEEKLY;BYDAY=SU",
                starts_on=date(2027, 1, 3),
                at=time(10),
                zone_mode=ZoneMode.FIXED,
                time_zone="Europe/Paris",
                if_missed=IfMissed.SKIP,
            ),
        )


class StopRepeating(Command[Repeating]):
    """The item repeats no more: its open occurrences go, its past ones stay."""

    command = "series.stop"
    item_id: UUID

    async def apply(self, session: AsyncSession) -> Done[Repeating]:
        item = await get_item(session, self.item_id, lock=True)
        series = await active_series(session, item.id, lock=True)
        if series is None:
            raise NotRepeatingError(item.title)
        await session.execute(
            delete(Occurrence).where(Occurrence.series_id == series.id, Occurrence.status == OccurrenceStatus.OPEN)
        )
        await session.execute(update(Series).where(Series.id == series.id).values(stopped_at=clock.now()))
        return Done(
            f"{quoted(item.title)} no longer repeats", await repeating(session, item.id), space_id=item.space_id
        )

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(item_id=(await example_repeating(session)).item_id)


async def example_repeating(session: AsyncSession, title: str = "Car inspection") -> Series:
    """An item repeating every 2 years, at a time in Paris, for the commands' examples."""
    item = await example_item(session, title)
    repeat = OnSchedule(
        rule="FREQ=YEARLY;INTERVAL=2",
        starts_on=clock.now().date(),
        at=time(9),
        zone_mode=ZoneMode.FIXED,
        time_zone="Europe/Paris",
    )
    await execute(session, SetRepeat(item_id=item.id, repeat=repeat), actor=Actor.YOU)
    series = await active_series(session, item.id)
    assert series is not None  # noqa: S101 - set above
    return series
