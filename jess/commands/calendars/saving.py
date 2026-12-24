"""
Bringing the copy of a calendar in line with what was read (tech §2.3).

A row is written only when something in it differs, whether the read was whole or of the changes: both leave the same
copy. An event outside the period the copy covers isn't kept.
"""

import uuid
from collections.abc import Iterable
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, insert, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.reading import EventsRead
from jess.db.calendar_models import CalendarEventRow, CalendarSync
from jess.db.connection_models import CalendarRow
from jess.db.user import require_user
from jess.providers.calendars import Role
from jess.providers.events import CalendarEvent, EventKind, Period
from jess.providers.problems import ProviderError

# What only you write. The others hold a sender's words, a contact's, or nobody knows whose
_YOUR_KINDS = frozenset({EventKind.NORMAL, EventKind.OUT_OF_OFFICE, EventKind.FOCUS_TIME, EventKind.WORKING_LOCATION})


def is_untrusted(event: CalendarEvent, calendar: CalendarRow, yours: frozenset[str]) -> bool:
    """
    Whether someone else may have written its text (tech §1.3): trusted only when all says it is you.

    `yours`: the addresses of your accounts. You wrote it, you or your calendar runs it, no guest may rewrite it, and
    the calendar is yours: the owner of another may rewrite what you put there. The provider's own "you" isn't enough:
    on a calendar shared with you, it is its owner.
    """
    written_by_you = event.author in yours and event.organizer in yours | {calendar.external_id.lower()}
    own_calendar = calendar.role == Role.OWNER
    return not (written_by_you and own_calendar and event.kind in _YOUR_KINDS and not event.guests_can_edit)


async def your_addresses(session: AsyncSession) -> frozenset[str]:
    """An account's main calendar has its address as its id."""
    rows = await session.execute(select(CalendarRow.external_id).where(CalendarRow.main))
    return frozenset(address.lower() for address in rows.scalars())


async def save_events(
    session: AsyncSession, calendar: CalendarRow, got: EventsRead, yours: frozenset[str], now: datetime
) -> bool:
    """Write what differs, and where the next read starts. Whether the copy changed."""
    covers = got.whole or await _covered(session, calendar.id)
    kept = {event.external_id: event for event in got.read.events if _touches(event, covers)}
    changed = await _delete_gone(session, calendar.id, got, kept)
    query = select(CalendarEventRow).where(CalendarEventRow.calendar_id == calendar.id)
    if got.whole is None:
        query = query.where(CalendarEventRow.external_id.in_(kept))
    rows = (await session.execute(query.execution_options(populate_existing=True))).scalars()
    known = {row.external_id: row for row in rows}
    added = []
    for external_id, event in kept.items():
        values = event.model_dump(exclude={"organizer", "guests_can_edit"})
        values["untrusted"] = is_untrusted(event, calendar, yours)
        if (row := known.get(external_id)) is None:
            added.append(values | {"id": uuid.uuid7(), "user_id": calendar.user_id, "calendar_id": calendar.id})
        elif differs := {name: value for name, value in values.items() if getattr(row, name) != value}:
            await session.execute(update(CalendarEventRow).where(CalendarEventRow.id == row.id).values(**differs))
            changed = True
    if added:
        await session.execute(insert(CalendarEventRow), added)
    place: dict[str, Any] = {"token": got.read.token, "last_read_at": now, "problem": None}
    if got.whole is not None:
        place |= {"covers_from": covers.starts_at, "covers_to": covers.ends_at, "whole_read_at": now}
    recovered = await _save_sync(session, calendar.id, place)
    return changed or bool(added) or recovered


async def save_problem(session: AsyncSession, calendar: CalendarRow, error: ProviderError) -> bool:
    """The calendar couldn't be read: its events and its token stay. Whether that is news."""
    return await _save_sync(session, calendar.id, {"problem": error.problem})


async def _covered(session: AsyncSession, calendar_id: UUID) -> Period:
    query = select(CalendarSync.covers_from, CalendarSync.covers_to).where(CalendarSync.calendar_id == calendar_id)
    starts_at, ends_at = (await session.execute(query)).one()
    if starts_at is None or ends_at is None:
        msg = "A calendar's changes were read before the calendar was"
        raise RuntimeError(msg)
    return Period(starts_at=starts_at, ends_at=ends_at)


def _touches(event: CalendarEvent, covers: Period) -> bool:
    if event.starts_on is not None and event.ends_on is not None:
        return event.ends_on > covers.starts_at.date() and event.starts_on < covers.ends_at.date()
    if event.starts_at is None or event.ends_at is None:
        return False
    return event.ends_at > covers.starts_at and event.starts_at < covers.ends_at


async def _delete_gone(session: AsyncSession, calendar_id: UUID, got: EventsRead, kept: Iterable[str]) -> bool:
    """A whole read has every event there is; one of the changes names those deleted, or moved out of the period."""
    gone = delete(CalendarEventRow).where(CalendarEventRow.calendar_id == calendar_id)
    if got.whole is not None:
        gone = gone.where(CalendarEventRow.external_id.not_in(list(kept)))
    else:
        ids = {*got.read.removed, *(event.external_id for event in got.read.events)} - set(kept)
        if not ids:
            return False
        # A repeating event deleted as a whole may be named once, by its own id
        series = CalendarEventRow.series_id.in_(got.read.removed) & CalendarEventRow.external_id.not_in(list(kept))
        gone = gone.where(or_(CalendarEventRow.external_id.in_(ids), series))
    return bool((await session.execute(gone.returning(CalendarEventRow.id))).scalars().all())


async def _save_sync(session: AsyncSession, calendar_id: UUID, values: dict[str, Any]) -> bool:
    """Whether the calendar's problem isn't the one it had. Only the account's one sync writes it, so nothing races."""
    query = select(CalendarSync.problem).where(CalendarSync.calendar_id == calendar_id)
    if (row := (await session.execute(query)).one_or_none()) is None:
        ids = {"calendar_id": calendar_id, "user_id": await require_user(session)}
        await session.execute(insert(CalendarSync).values(**ids, **values))
    else:
        await session.execute(update(CalendarSync).where(CalendarSync.calendar_id == calendar_id).values(**values))
    return (row.problem if row else None) != values["problem"]
