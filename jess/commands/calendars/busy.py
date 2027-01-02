"""
Your busy time (tech §2.3): the one thing planning may use, over every calendar of every account.

It fails closed. The accounts are synced first; if one calendar can't be read, or the period goes past what the copy
covers, the answer is a refusal that says why, never the part that is known.
"""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import times_of, touches
from jess.commands.calendars.reading import MARGIN
from jess.commands.calendars.syncing import UnreadCalendar, sync_accounts
from jess.commands.secrets.client import SecretsClient
from jess.commands.zones import current_zone
from jess.db.calendar_models import CalendarEventRow, CalendarSync
from jess.db.connection_models import CalendarRow, Connection
from jess.db.time_off_models import TimeOff
from jess.providers.events import EventKind, Period, Reply


class BusyRange(BaseModel):
    """One meeting, from when to when it takes your time. Two may overlap."""

    model_config = ConfigDict(frozen=True)

    starts_at: datetime
    ends_at: datetime
    # You are away: no meeting
    out_of_office: bool
    # It makes a space off (`jess.commands.time_off`): a plan keeps out of it for that space alone
    time_off: bool = False
    # `calendar_events`: several when the meeting is in several of your calendars
    event_ids: tuple[UUID, ...]


class BusyTime(BaseModel):
    """Every range that touches the period, whole, the earliest first."""

    model_config = ConfigDict(frozen=True)

    ranges: tuple[BusyRange, ...]


class BusyRefused(BaseModel):
    """Your busy time isn't known, so nothing may be planned."""

    model_config = ConfigDict(frozen=True)

    unread: tuple[UnreadCalendar, ...] = ()
    # The period asked for goes past this one, which the copy of every calendar covers
    covers: Period | None = None


async def busy_time(
    session: AsyncSession, client: SecretsClient, period: Period, now: datetime
) -> BusyTime | BusyRefused:
    """
    When you are busy in the period, in your time zone, after a sync of every account.

    An account you never signed in to has no calendar yet, so it is left out. Raises `NoTimeZoneError` without a time
    zone: whole days can't be placed.
    """
    await current_zone(session)
    signed_in = select(Connection.id).where(Connection.account_id.is_not(None))
    unread = await sync_accounts(session, client, (await session.execute(signed_in)).scalars().all(), now)
    if unread:
        return BusyRefused(unread=tuple(unread))
    return await copied_busy_time(session, period)


async def copied_busy_time(session: AsyncSession, period: Period) -> BusyTime | BusyRefused:
    """The same from the copy as it is, for who has just had it synced."""
    zone = await current_zone(session)
    covers = await covered_period(session)
    if covers and not (covers.starts_at <= period.starts_at and period.ends_at <= covers.ends_at):
        return BusyRefused(covers=covers)
    row = CalendarEventRow
    tied = exists().where(TimeOff.calendar_id == CalendarRow.external_id, TimeOff.event_id == row.external_id)
    query = (
        select(row, CalendarRow.main, tied)
        .join(CalendarRow, CalendarRow.id == row.calendar_id)
        .where(row.busy, or_(row.reply.is_(None), row.reply != Reply.DECLINED), touches(period, zone))
        .order_by(row.id)
        .execution_options(populate_existing=True)
    )
    # The same meeting in two calendars: one uid at one time
    meetings: dict[tuple[str, datetime, datetime], BusyRange] = {}
    for event, main, is_off in (await session.execute(query)).all():
        starts_at, ends_at = times_of(event, zone)
        if ends_at <= starts_at or ends_at <= period.starts_at:
            continue
        key = (event.uid or str(event.id), starts_at, ends_at)
        seen = meetings.get(key)
        meetings[key] = BusyRange(
            starts_at=starts_at,
            ends_at=ends_at,
            # On a calendar shared with you, it is someone else who is away
            out_of_office=(main and event.kind == EventKind.OUT_OF_OFFICE) or (seen is not None and seen.out_of_office),
            time_off=is_off or (seen is not None and seen.time_off),
            event_ids=(*(seen.event_ids if seen else ()), event.id),
        )
    return BusyTime(ranges=tuple(sorted(meetings.values(), key=lambda each: (each.starts_at, each.ends_at))))


async def covered_period(session: AsyncSession) -> Period | None:
    """What every calendar's copy covers for sure, None without a calendar."""
    query = select(func.max(CalendarSync.covers_from), func.min(CalendarSync.covers_to))
    starts_at, ends_at = (await session.execute(query)).one()
    return Period(starts_at=starts_at + MARGIN, ends_at=ends_at - MARGIN) if starts_at and ends_at else None
