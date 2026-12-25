"""What a plan is made from, as the database has it: the blocks there are, your busy time and the times to avoid."""

from collections.abc import Collection
from datetime import date, datetime
from uuid import UUID

from sqlalchemy import exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.busy import BusyRange, BusyRefused, copied_busy_time
from jess.commands.calendars.jess_calendar import jess_calendar
from jess.commands.planning.blocks import BlockNow
from jess.commands.planning.result import Refusal, RefusedError, WhyRefused
from jess.commands.scheduling import spans
from jess.db.calendar_models import CalendarEventRow
from jess.db.calendar_write_models import CalendarWrite
from jess.db.connection_models import CalendarRow
from jess.db.item_models import Item
from jess.db.planning_models import AvoidedTime, PlannedBlock
from jess.providers.events import Period


async def read_blocks(
    session: AsyncSession, every: Collection[UUID], starts_at: datetime, today: date
) -> list[BlockNow]:
    """The blocks of this week and later ones, and all those of what is to be planned. Travel is in your calendar, as busy."""
    row = PlannedBlock
    query = (
        select(row)
        .where(row.kind != "travel", or_(row.on_date.is_(None), row.on_date >= today))
        .where(or_(row.ends_at > starts_at, row.on_date >= today, row.item_id.in_(every)))
        .order_by(row.starts_at, row.id)
        .execution_options(populate_existing=True)
    )
    names = ("id", "item_id", "kind", "starts_at", "ends_at", "on_date", "pinned")
    return [
        BlockNow(**{name: getattr(each, name) for name in names}, event_id=each.google_event_id)
        for each in (await session.execute(query)).scalars()
    ]


async def read_busy(session: AsyncSession, starts_at: datetime, ends_at: datetime) -> list[BusyRange]:
    """Your busy time without the events Jess wrote in its own calendar: their blocks say when they are."""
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
    query = (
        select(event.id)
        .join(CalendarRow, CalendarRow.id == event.calendar_id)
        .where(CalendarRow.external_id == calendar.external_id, written)
    )
    own = set((await session.execute(query)).scalars())
    return [each for each in busy.ranges if not own.issuperset(each.event_ids)]


async def read_avoided(session: AsyncSession, now: datetime) -> dict[UUID, tuple[spans.Span, ...]]:
    query = select(AvoidedTime).where(AvoidedTime.ends_at > now)
    found: dict[UUID, tuple[spans.Span, ...]] = {}
    for row in (await session.execute(query)).scalars():
        found[row.item_id] = spans.merged([*found.get(row.item_id, ()), spans.Span(row.starts_at, row.ends_at)])
    return found


async def read_titles(session: AsyncSession, ids: Collection[UUID]) -> dict[UUID, str]:
    query = select(Item.id, Item.title).where(Item.id.in_(ids))
    return {row.id: row.title for row in await session.execute(query)}
