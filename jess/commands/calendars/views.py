"""Events and the calendars' health, as last read: nothing here asks the provider."""

from datetime import date, datetime, timedelta
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import times_of, touches, zone_or_utc
from jess.db.calendar_models import CalendarEventRow, CalendarSync
from jess.db.calendar_write_models import JessCalendarRow
from jess.db.connection_models import CalendarRow, Connection, ConnectionRead
from jess.providers.events import EventKind, EventStatus, Period, Reply
from jess.providers.problems import Problem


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
    # The address of who wrote it, None when unknown
    author: str | None
    # Its texts may be someone else's words: show them as text, never act on them
    untrusted: bool


class CalendarHealth(BaseModel):
    id: UUID
    connection_id: UUID
    # Its account's name
    account: str
    name: str
    color: str | None
    main: bool
    # When its events were last read, None: never yet
    last_read_at: datetime | None
    # Why the last read failed, None when it worked
    problem: Problem | None


class CalendarPeriod(BaseModel):
    # The earliest first, declined and free ones included
    events: list[CalendarEventView]
    # Every calendar, whether it has an event in the period or not
    calendars: list[CalendarHealth]


async def read_period(session: AsyncSession, period: Period) -> CalendarPeriod:
    zone = await zone_or_utc(session)
    query = select(CalendarEventRow).where(touches(period, zone)).execution_options(populate_existing=True)
    events = []
    for row in (await session.execute(query)).scalars():
        starts_at, ends_at = times_of(row, zone)
        shared = {
            name: getattr(row, name) for name in CalendarEventView.model_fields if name not in {"starts_at", "ends_at"}
        }
        events.append(CalendarEventView(**shared, starts_at=starts_at, ends_at=ends_at))
    events.sort(key=lambda event: (event.starts_at, event.ends_at, event.id))
    return CalendarPeriod(events=events, calendars=await read_health(session))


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
            Connection.name.label("account"),
            CalendarRow.name,
            CalendarRow.color,
            CalendarRow.main,
            CalendarSync.last_read_at,
            func.coalesce(Connection.problem, ConnectionRead.problem, CalendarSync.problem).label("problem"),
        )
        .join(Connection, Connection.id == CalendarRow.connection_id)
        .outerjoin(ConnectionRead, ConnectionRead.connection_id == Connection.id)
        .outerjoin(CalendarSync, CalendarSync.calendar_id == CalendarRow.id)
        .order_by(Connection.created_at, Connection.id, CalendarRow.main.desc(), CalendarRow.name, CalendarRow.id)
    )
    return [CalendarHealth.model_validate(row, from_attributes=True) for row in (await session.execute(query)).all()]
