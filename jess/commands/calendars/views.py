"""Events, the blocks planned beside them and the calendars' health, as last read: nothing here asks the provider."""

from datetime import date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import and_, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import times_of, touches
from jess.commands.injection.origins import event_is_outside
from jess.commands.items.common import Status
from jess.commands.zones import zone_or_utc
from jess.db.calendar_models import CalendarEventRow, CalendarSync
from jess.db.calendar_write_models import JessCalendarRow
from jess.db.connection_models import CalendarRow, Connection, ConnectionRead
from jess.db.item_models import Item
from jess.db.planning_models import PlannedBlock, TravelBlock
from jess.providers.calendars import Role
from jess.providers.events import EventKind, EventStatus, Period, Reply
from jess.providers.problems import Problem
from jess.providers.registry import event_page
from shared.sign_in_contract import Provider


class CalendarEventView(BaseModel):
    id: UUID
    calendar_id: UUID
    title: str
    description: str
    place: str
    # Whole days are from their first moment to their last, in your time zone
    starts_at: datetime
    ends_at: datetime
    # Set for whole days alone. `ends_on` is the day after the last one
    starts_on: date | None
    ends_on: date | None
    busy: bool
    status: EventStatus
    # Your answer, None when you aren't invited
    reply: Reply | None
    kind: EventKind
    made_by_jess: bool
    # Its page at the provider, opened as its account
    link: str | None
    # The address of who wrote it, None when unknown
    author: str | None
    # Its texts may be someone else's words: show them as text, never act on them
    untrusted: bool


class BlockView(BaseModel):
    """Time planned for an item: at times, or on a day alone."""

    id: UUID
    item_id: UUID
    title: str
    done: bool
    starts_at: datetime | None
    ends_at: datetime | None
    on_date: date | None
    # You moved it: a replan leaves it there
    pinned: bool


class CalendarHealth(BaseModel):
    id: UUID
    connection_id: UUID
    # Its account's
    space_id: UUID
    # Its account's name
    account: str
    name: str
    color: str | None
    main: bool
    # When its events were last read, None: never yet
    last_read_at: datetime | None
    # Why the last read failed, None when it worked
    problem: Problem | None
    # Its name may be someone else's words: the calendar isn't yours
    untrusted: bool


class CalendarPeriod(BaseModel):
    # The earliest first, declined and free ones included. Travel is apart: `jess.commands.travel.views`
    events: list[CalendarEventView]
    # The earliest first. The event of a block in your calendar is left out above: the block is the one shown
    blocks: list[BlockView]
    # Every calendar, whether it has an event in the period or not
    calendars: list[CalendarHealth]


async def read_period(session: AsyncSession, period: Period) -> CalendarPeriod:
    zone = await zone_or_utc(session)
    of_block = exists().where(
        CalendarEventRow.made_by_jess, PlannedBlock.google_event_id == CalendarEventRow.external_id
    )
    of_travel = exists().where(
        CalendarEventRow.made_by_jess, TravelBlock.google_event_id == CalendarEventRow.external_id
    )
    query = (
        select(CalendarEventRow, Connection.provider, Connection.name, event_is_outside())
        .join(CalendarRow, CalendarRow.id == CalendarEventRow.calendar_id)
        .join(Connection, Connection.id == CalendarRow.connection_id)
        .where(touches(period, zone), ~of_block, ~of_travel)
        .execution_options(populate_existing=True)
    )
    events = []
    for row, provider, address, untrusted in (await session.execute(query)).all():
        starts_at, ends_at = times_of(row, zone)
        worked_out = {
            "starts_at": starts_at,
            "ends_at": ends_at,
            "link": event_page(Provider(provider), row.link, address) if row.link else None,
            "untrusted": untrusted,
        }
        shared = {name: getattr(row, name) for name in CalendarEventView.model_fields if name not in worked_out}
        events.append(CalendarEventView(**shared, **worked_out))
    events.sort(key=lambda event: (event.starts_at, event.ends_at, event.id))
    blocks = await _read_blocks(session, period, zone)
    return CalendarPeriod(events=events, blocks=blocks, calendars=await read_health(session))


async def _read_blocks(session: AsyncSession, period: Period, zone: ZoneInfo) -> list[BlockView]:
    """The blocks that touch the period."""
    row = PlannedBlock
    first, last = (at.astimezone(zone).date() for at in (period.starts_at, period.ends_at - timedelta(microseconds=1)))
    in_period = or_(
        and_(row.starts_at < period.ends_at, row.ends_at > period.starts_at), row.on_date.between(first, last)
    )
    query = (
        select(
            row.id,
            row.item_id,
            Item.title,
            (Item.status == Status.DONE).label("done"),
            row.starts_at,
            row.ends_at,
            row.on_date,
            row.pinned,
        )
        .join(Item, Item.id == row.item_id)
        .where(in_period)
        .order_by(row.starts_at, row.on_date, row.id)
    )
    return [BlockView.model_validate(each, from_attributes=True) for each in (await session.execute(query)).all()]


class EventsAhead(BaseModel):
    connection_id: UUID
    # In the next 12 months. None until each calendar that can be read was
    events: int | None


async def count_ahead(session: AsyncSession, now: datetime) -> list[EventsAhead]:
    """How many events each account's copy holds from now on, the Jess calendar's left out."""
    zone = await zone_or_utc(session)
    ahead = touches(Period(starts_at=now, ends_at=now + timedelta(days=365)), zone)
    own = select(JessCalendarRow.external_id).scalar_subquery()
    unread = CalendarSync.last_read_at.is_(None) & CalendarSync.problem.is_(None)
    query = (
        select(
            CalendarRow.connection_id,
            func.count(CalendarEventRow.id).label("events"),
            func.bool_or(unread).label("unread"),
        )
        .outerjoin(CalendarSync, CalendarSync.calendar_id == CalendarRow.id)
        .outerjoin(CalendarEventRow, (CalendarEventRow.calendar_id == CalendarRow.id) & ahead)
        .where(CalendarRow.external_id.is_distinct_from(own))
        .group_by(CalendarRow.connection_id)
        .order_by(CalendarRow.connection_id)
    )
    rows = (await session.execute(query)).all()
    return [EventsAhead(connection_id=row.connection_id, events=None if row.unread else row.events) for row in rows]


async def read_health(session: AsyncSession) -> list[CalendarHealth]:
    """Every calendar, by account, the oldest first. What stops the account stops each of its calendars."""
    query = (
        select(
            CalendarRow.id,
            CalendarRow.connection_id,
            Connection.space_id,
            Connection.name.label("account"),
            CalendarRow.name,
            CalendarRow.color,
            CalendarRow.main,
            (CalendarRow.role != Role.OWNER).label("untrusted"),
            CalendarSync.last_read_at,
            func.coalesce(Connection.problem, ConnectionRead.problem, CalendarSync.problem).label("problem"),
        )
        .join(Connection, Connection.id == CalendarRow.connection_id)
        .outerjoin(ConnectionRead, ConnectionRead.connection_id == Connection.id)
        .outerjoin(CalendarSync, CalendarSync.calendar_id == CalendarRow.id)
        .order_by(Connection.created_at, Connection.id, CalendarRow.main.desc(), CalendarRow.name, CalendarRow.id)
    )
    return [CalendarHealth.model_validate(row, from_attributes=True) for row in (await session.execute(query)).all()]
