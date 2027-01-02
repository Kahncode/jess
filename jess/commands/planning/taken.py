"""The time that is taken when a plan is made: your calendars', and what each task was moved away from."""

from collections.abc import Iterable
from datetime import datetime
from uuid import UUID

from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.busy import BusyRange, BusyRefused, copied_busy_time
from jess.commands.calendars.jess_calendar import jess_calendar
from jess.commands.planning.result import Refusal, RefusedError, WhyRefused
from jess.commands.scheduling import spans
from jess.db.calendar_models import CalendarEventRow
from jess.db.calendar_write_models import CalendarWrite
from jess.db.connection_models import CalendarRow
from jess.db.planning_models import AvoidedTime, TravelBlock
from jess.db.review_models import ReviewTime
from jess.providers.events import Period
from jess.solver.types import Busy


async def taken_time(session: AsyncSession, starts_at: datetime, ends_at: datetime) -> list[BusyRange]:
    """
    Your busy time without the events Jess wrote in its own calendar: their blocks say when they are.

    The time kept for the weekly review is yours, though: no block says it.

    Nor its travel, which follows the plan (`trips`), but for the trips you moved: they are where you left them.
    """
    busy = await copied_busy_time(session, Period(starts_at=starts_at, ends_at=ends_at))
    if isinstance(busy, BusyRefused):
        raise RefusedError(Refusal(why=WhyRefused.CALENDAR_UNREAD, unread=busy.unread))
    calendar = await jess_calendar(session)
    if calendar is None:
        raise RefusedError(Refusal(why=WhyRefused.NO_JESS_CALENDAR))
    event, write = CalendarEventRow, CalendarWrite
    written = exists().where(
        write.calendar_id == calendar.external_id, write.event_id == event.external_id, write.state == "done"
    )
    review = ReviewTime
    for_review = exists().where(review.calendar_id == CalendarRow.external_id, review.event_id == event.external_id)
    query = (
        select(event.id)
        .join(CalendarRow, CalendarRow.id == event.calendar_id)
        .where(CalendarRow.external_id == calendar.external_id, written, ~for_review)
    )
    own = set((await session.execute(query)).scalars())
    trip = TravelBlock
    trips = (
        select(event.id)
        .join(CalendarRow, CalendarRow.id == event.calendar_id)
        .join(trip, (trip.google_calendar_id == CalendarRow.external_id) & (trip.google_event_id == event.external_id))
        .where(event.made_by_jess, ~trip.yours)
    )
    own.update((await session.execute(trips)).scalars())
    return [each for each in busy.ranges if not own.issuperset(each.event_ids)]


def for_every_space(taken: Iterable[BusyRange]) -> list[BusyRange]:
    """What no task may be planned over: time off is only for those of its space (`rules.where_allowed`)."""
    return [each for each in taken if not each.time_off]


def as_busy(taken: Iterable[BusyRange]) -> tuple[Busy, ...]:
    """As the solver takes it."""
    return tuple(
        Busy(starts_at=each.starts_at, ends_at=each.ends_at, is_meeting=not each.out_of_office) for each in taken
    )


async def avoided_times(session: AsyncSession, now: datetime) -> dict[UUID, tuple[spans.Span, ...]]:
    query = select(AvoidedTime).where(AvoidedTime.ends_at > now)
    found: dict[UUID, tuple[spans.Span, ...]] = {}
    for row in (await session.execute(query)).scalars():
        found[row.item_id] = spans.merged([*found.get(row.item_id, ()), spans.Span(row.starts_at, row.ends_at)])
    return found
