"""
Bringing the copy of a calendar in line with what was read (tech §2.3).

A row is written only when something in it differs, whether the read was whole or of the changes: both leave the same
copy. An event outside the period the copy covers isn't kept.
"""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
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

# From when to when: at times, or on whole days
type _When = tuple[datetime | None, datetime | None, date | None, date | None]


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


@dataclass(frozen=True)
class Saved:
    # Whether open screens have something new to show
    news: bool
    # How many events were added, changed or deleted, in the time the copy covered already
    changed: int


async def save_events(
    session: AsyncSession, calendar: CalendarRow, got: EventsRead, yours: frozenset[str], now: datetime
) -> Saved:
    """Write what differs, and where the next read starts."""
    before = await _covered(session, calendar.id)
    if (covers := got.whole or before) is None:
        msg = "A calendar's changes were read before the calendar was"
        raise RuntimeError(msg)
    kept = {event.external_id: event for event in got.read.events if _touches(event, covers)}
    gone = await _delete_gone(session, calendar.id, got, kept)
    # Those that only left the range, as days go by, didn't change
    changed = sum(_overlaps(row, covers) for row in gone)
    query = select(CalendarEventRow).where(CalendarEventRow.calendar_id == calendar.id)
    if got.whole is None:
        query = query.where(CalendarEventRow.external_id.in_(kept))
    rows = (await session.execute(query.execution_options(populate_existing=True))).scalars()
    known = {row.external_id: row for row in rows}
    added = []
    for external_id, event in kept.items():
        values = event.model_dump(exclude={"organizer", "guests_can_edit"})
        # As the row holds them
        values["guests"] = list(event.guests)
        values["untrusted"] = is_untrusted(event, calendar, yours)
        if (row := known.get(external_id)) is None:
            added.append(values | {"id": uuid.uuid7(), "user_id": calendar.user_id, "calendar_id": calendar.id})
        elif differs := {name: value for name, value in values.items() if getattr(row, name) != value}:
            await session.execute(update(CalendarEventRow).where(CalendarEventRow.id == row.id).values(**differs))
            changed += 1
    if added:
        await session.execute(insert(CalendarEventRow), added)
        # Nor did those that entered it
        changed += sum(before is not None and _touches(kept[each["external_id"]], before) for each in added)
    place: dict[str, Any] = {"token": got.read.token, "last_read_at": now, "problem": None}
    if changed:
        place["changes"] = CalendarSync.changes + changed if before is not None else changed
    if got.whole is not None:
        place |= {"covers_from": covers.starts_at, "covers_to": covers.ends_at, "whole_read_at": now}
    recovered = await _save_sync(session, calendar.id, place)
    return Saved(news=bool(changed or gone or added) or recovered, changed=changed)


async def save_problem(session: AsyncSession, calendar: CalendarRow, error: ProviderError) -> bool:
    """The calendar couldn't be read: its events and its token stay. Whether that is news."""
    return await _save_sync(session, calendar.id, {"problem": error.problem})


async def _covered(session: AsyncSession, calendar_id: UUID) -> Period | None:
    query = select(CalendarSync.covers_from, CalendarSync.covers_to).where(CalendarSync.calendar_id == calendar_id)
    row = (await session.execute(query)).one_or_none()
    if row is None or row.covers_from is None or row.covers_to is None:
        return None
    return Period(starts_at=row.covers_from, ends_at=row.covers_to)


def _touches(event: CalendarEvent, covers: Period) -> bool:
    return _overlaps((event.starts_at, event.ends_at, event.starts_on, event.ends_on), covers)


def _overlaps(when: _When, covers: Period) -> bool:
    starts_at, ends_at, starts_on, ends_on = when
    if starts_on is not None and ends_on is not None:
        return ends_on > covers.starts_at.date() and starts_on < covers.ends_at.date()
    if starts_at is None or ends_at is None:
        return False
    return ends_at > covers.starts_at and starts_at < covers.ends_at


async def _delete_gone(session: AsyncSession, calendar_id: UUID, got: EventsRead, kept: Iterable[str]) -> list[_When]:
    """When each event deleted was. A whole read has every event there is; one of the changes names those deleted, or moved out of the period."""
    gone = delete(CalendarEventRow).where(CalendarEventRow.calendar_id == calendar_id)
    if got.whole is not None:
        gone = gone.where(CalendarEventRow.external_id.not_in(list(kept)))
    else:
        ids = {*got.read.removed, *(event.external_id for event in got.read.events)} - set(kept)
        if not ids:
            return []
        # A repeating event deleted as a whole may be named once, by its own id
        series = CalendarEventRow.series_id.in_(got.read.removed) & CalendarEventRow.external_id.not_in(list(kept))
        gone = gone.where(or_(CalendarEventRow.external_id.in_(ids), series))
    row = CalendarEventRow
    times = gone.returning(row.starts_at, row.ends_at, row.starts_on, row.ends_on)
    return [(each[0], each[1], each[2], each[3]) for each in (await session.execute(times)).all()]


async def _save_sync(session: AsyncSession, calendar_id: UUID, values: dict[str, Any]) -> bool:
    """Whether the calendar's problem isn't the one it had. Only the account's one sync writes it, so nothing races."""
    query = select(CalendarSync.problem).where(CalendarSync.calendar_id == calendar_id)
    if (row := (await session.execute(query)).one_or_none()) is None:
        ids = {"calendar_id": calendar_id, "user_id": await require_user(session)}
        await session.execute(insert(CalendarSync).values(**ids, **values))
    else:
        await session.execute(update(CalendarSync).where(CalendarSync.calendar_id == calendar_id).values(**values))
    return (row.problem if row else None) != values["problem"]
