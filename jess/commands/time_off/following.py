"""
Time off follows its event (features §7b, D206), in the sync that reads the calendar.

- An out-of-office event on an account's main calendar makes you off in the account's space, when it covers at least one
  whole day of work. A shorter one is only busy time.
- Time off moves with its event, and ends when the event is deleted, or too short to count any more. One that had begun
  is kept with when it ended: what waited is told the next morning.

An event is known by its ids, so a calendar read again changes nothing.
"""

from collections.abc import Collection, Sequence
from datetime import datetime, timedelta
from typing import Self
from uuid import UUID, uuid7
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict
from sqlalchemy import ColumnElement, and_, func, insert, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import times_of
from jess.commands.followers import follow_tables
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.scheduling import spans
from jess.commands.scheduling.windows import WindowView, list_windows
from jess.commands.series import clock
from jess.commands.series.rules import comes_at
from jess.commands.time_off.rows import When, end, off_in
from jess.commands.zones import zone_or_utc
from jess.db.calendar_models import CalendarEventRow, CalendarSync
from jess.db.connection_models import CalendarRow, Connection
from jess.db.time_off_models import TimeOff
from jess.db.user import require_user
from jess.providers.events import EventKind

_DAY = timedelta(days=1)


async def _keep_plan_up(session: AsyncSession) -> None:
    """What you said, or its undo, may leave a block where its space is off: it moves as for an appointment."""
    from jess.commands.planning.arriving import queue_after_sync  # noqa: PLC0415 - the plan reads what is off

    await queue_after_sync(session, clock.now())


follow_tables(("time_off", "holiday_calendars", "holidays_left_out", "holidays_worked"), _keep_plan_up)


class Followed(BaseModel):
    """`row_id`: the time off that moves, None for one to add."""

    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)
    row_id: UUID | None
    space_id: UUID
    event_id: str
    when: When


class FollowTimeOff(Command[None]):
    """What a calendar says now. The event was changed in the calendar, so that is where it is taken back."""

    command = "time_off.follow"
    final = True
    calendar_id: str
    followed: tuple[Followed, ...] = ()
    ended: tuple[UUID, ...] = ()

    async def apply(self, session: AsyncSession) -> Done[None]:
        row = TimeOff
        now, zone = clock.now(), await zone_or_utc(session)
        gone = {each.id: each for each in await _rows(session, self.ended)}
        ended = {each.space_id for each in gone.values()}
        begun = [each.id for each in gone.values() if times_of(each, zone)[0] <= now]
        await session.execute(update(row).where(row.id.in_(begun)).values(ended_at=now))
        await end(session, gone.keys() - set(begun))
        known = {each.id: each for each in await _rows(session, [each.row_id for each in self.followed if each.row_id])}
        for each in self.followed:
            if each.row_id is not None:
                was = known.get(each.row_id)
                cut_short = (
                    was is not None and _under_way(was, now, zone) and times_of(row(**each.when.values), zone)[1] <= now
                )
                values = each.when.values | {"ended_at": now if cut_short else None}
                await session.execute(update(row).where(row.id == each.row_id).values(**values))
                continue
            said = {"space_id": each.space_id, "calendar_id": self.calendar_id, "event_id": each.event_id}
            ids = {"id": uuid7(), "user_id": await require_user(session)}
            await session.execute(insert(row).values(**ids, **said, **each.when.values))
        spaces = {each.space_id for each in self.followed} | ended
        named = await off_in(session, spaces) if spaces else ""
        changed = f"Your time off {named} follows your calendar" if self.followed else f"Your time off {named} ended"
        return Done(changed, None, space_id=next(iter(spaces)) if len(spaces) == 1 else None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.time_off.adding import RecordTimeOff  # noqa: PLC0415 - for the example alone

        added = await RecordTimeOff.example(session)
        await execute(session, added, actor=Actor.YOU)
        query = select(TimeOff).where(TimeOff.event_id == added.event_id)
        row = (await session.execute(query)).scalar_one()
        when = When(starts_on=row.starts_on, ends_on=row.ends_on and row.ends_on + _DAY)
        moved = Followed(row_id=row.id, space_id=row.space_id, event_id=row.event_id, when=when)
        return cls(calendar_id=added.calendar_id, followed=(moved,))


async def _rows(session: AsyncSession, ids: Collection[UUID]) -> Sequence[TimeOff]:
    query = select(TimeOff).where(TimeOff.id.in_(ids)).execution_options(populate_existing=True)
    return (await session.execute(query)).scalars().all()


def _under_way(row: TimeOff, now: datetime, zone: ZoneInfo) -> bool:
    starts_at, ends_at = times_of(row, zone)
    return row.ended_at is None and starts_at <= now < ends_at


async def follow_events(session: AsyncSession, calendar_id: UUID) -> None:
    """A calendar's copy was just read from the provider."""
    query = (
        select(CalendarRow, Connection.space_id, CalendarSync)
        .join(Connection, Connection.id == CalendarRow.connection_id)
        .join(CalendarSync, CalendarSync.calendar_id == CalendarRow.id)
        .where(CalendarRow.id == calendar_id)
    )
    calendar, space_id, sync = (await session.execute(query)).one()
    rows = await _tied(session, calendar.external_id)
    events = await _events(session, calendar, {row.event_id for row in rows})
    if not rows and not events:
        return
    zone, windows = await zone_or_utc(session), [each for each in await list_windows(session) if each.work]
    followed: list[Followed] = []
    ended = [row.id for row in rows if row.event_id not in events and await _was_read(session, row, sync, zone)]
    for event in events.values():
        when, tied = When.of(event), [row for row in rows if row.event_id == event.external_id]
        if calendar.main and event.kind == EventKind.OUT_OF_OFFICE:
            # The account's space, also once the account moved to another
            counts = is_time_off(spans.Span(*times_of(event, zone)), windows, zone)
            ended += [row.id for row in tied if not counts or row.space_id != space_id]
            tied = [row for row in tied if counts and row.space_id == space_id]
            if counts and not tied:
                new = Followed(row_id=None, space_id=space_id, event_id=event.external_id, when=when)
                followed.append(new)
        elif times_of(event, zone)[0] >= times_of(event, zone)[1]:
            continue
        followed += [
            Followed(row_id=row.id, space_id=row.space_id, event_id=row.event_id, when=when)
            for row in tied
            # One that had ended goes on when its event is back
            if When.of(row) != when or (row.ended_at is not None and times_of(event, zone)[1] > clock.now())
        ]
    over = {row.id for row in rows if row.ended_at is not None}
    ended = [each for each in ended if each not in over]
    if followed or ended:
        said = FollowTimeOff(calendar_id=calendar.external_id, followed=tuple(followed), ended=tuple(ended))
        await execute(session, said, actor=Actor.JESS)


def is_time_off(span: spans.Span, work: list[WindowView], zone: ZoneInfo) -> bool:
    """Whether it covers all the work windows of one of its days, or the whole of a day that has none."""
    for day in spans.days_of(span, zone):
        whole = spans.Span(comes_at(day, None, zone), comes_at(day + _DAY, None, zone))
        hours = [
            hour
            for each in work
            for hour in spans.spans_of(each.hours.on, ZoneInfo(each.time_zone) if each.time_zone else zone, whole)
        ]
        if not spans.without(spans.merged(hours) or (whole,), (span,)):
            return True
    return False


async def _tied(session: AsyncSession, external_id: str) -> list[TimeOff]:
    query = select(TimeOff).where(TimeOff.calendar_id == external_id).order_by(TimeOff.id)
    return list((await session.execute(query.execution_options(populate_existing=True))).scalars())


async def _events(session: AsyncSession, calendar: CalendarRow, tied: set[str]) -> dict[str, CalendarEventRow]:
    row = CalendarEventRow
    wanted: list[ColumnElement[bool]] = [row.external_id.in_(tied)]
    if calendar.main:
        wanted.append(and_(row.kind == EventKind.OUT_OF_OFFICE, row.made_by_jess.is_(False)))
    query = select(row).where(row.calendar_id == calendar.id, or_(*wanted)).order_by(row.id)
    found = (await session.execute(query.execution_options(populate_existing=True))).scalars()
    return {each.external_id: each for each in found}


async def _was_read(session: AsyncSession, row: TimeOff, sync: CalendarSync, zone: ZoneInfo) -> bool:
    """Whether its event would be in the copy if it were still there: not one written while the calendar was read."""
    starts_at, ends_at = times_of(row, zone)
    if sync.covers_from is None or sync.covers_to is None:
        return False
    if ends_at <= sync.covers_from or starts_at >= sync.covers_to:
        return False
    before = select(func.now() > row.created_at)
    return bool((await session.execute(before)).scalar_one())
