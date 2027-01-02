"""
Which meetings need notes now (features §14): today's still to come, at a time, with someone else.

A row is claimed for a run before it starts, so none is made twice, and a failure is tried a few times and no more.
"""

import hashlib
import json
from collections.abc import Sequence
from datetime import datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import exists, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import starts
from jess.commands.calendars.saving import your_addresses
from jess.commands.zones import zone_or_utc
from jess.db.calendar_models import CalendarEventRow
from jess.db.connection_models import CalendarRow
from jess.db.meeting_note_models import MeetingNotesRow
from jess.db.time_models import Run
from jess.db.user import require_user
from jess.providers.calendars import Role
from jess.providers.events import EventKind, Reply

# When a day's notes begin to be made, where you are
MORNING = time(5)
# For the event as it is: a change that makes new notes counts anew
MOST_TRIES = 3
# In one run: the next one goes on
_AT_ONCE = 10


def digest_of_event(event: CalendarEventRow, zone: ZoneInfo) -> str:
    """What its notes depend on. An hour later on the same day, they still hold."""
    day = event.starts_at.astimezone(zone).date() if event.starts_at else event.starts_on
    said = [event.title, event.description, sorted(event.guests), str(day)]
    return hashlib.sha256(json.dumps(said).encode()).hexdigest()


def others_at(event: CalendarEventRow, yours: frozenset[str]) -> list[str]:
    """Its guests who aren't you, at any account of yours, in lower case."""
    return sorted({each.lower() for each in event.guests} - yours)


async def to_make(session: AsyncSession, now: datetime) -> list[tuple[CalendarEventRow, str]]:
    """The events, the first to start first, each with its digest."""
    zone, event = await zone_or_utc(session), CalendarEventRow
    here = now.astimezone(zone)
    if here.time() < MORNING:
        return []
    query = (
        select(event, MeetingNotesRow, exists().where(Run.id == MeetingNotesRow.run_id, Run.status == "running"))
        .join(CalendarRow, CalendarRow.id == event.calendar_id)
        .outerjoin(MeetingNotesRow, MeetingNotesRow.event_id == event.id)
        # On a calendar shared with you, it is somebody else's meeting
        .where(CalendarRow.role == Role.OWNER, ~event.made_by_jess, event.kind == EventKind.NORMAL)
        .where(func.cardinality(event.guests) > 0, event.reply.is_distinct_from(Reply.DECLINED))
        .where(event.starts_at > now, event.starts_at < starts(here.date() + timedelta(days=1), zone))
        .order_by(event.starts_at, event.id)
        .execution_options(populate_existing=True)
    )
    yours, found = await your_addresses(session), []
    for row, kept, running in (await session.execute(query)).all():
        digest = digest_of_event(row, zone)
        same = kept is not None and kept.digest == digest
        if running or not others_at(row, yours) or (same and (kept.notes or kept.tries >= MOST_TRIES)):
            continue
        found.append((row, digest))
    return found[:_AT_ONCE]


async def claim(session: AsyncSession, wanted: Sequence[tuple[CalendarEventRow, str]], run_id: UUID) -> None:
    """Counted before it is tried: a run that dies has used its try."""
    row, user_id = MeetingNotesRow, await require_user(session)
    for event, digest in wanted:
        new = insert(row).values(event_id=event.id, user_id=user_id, digest=digest, run_id=run_id, tries=1)
        again = {"digest": digest, "run_id": run_id, "notes": None, "made_at": None}
        tries = func.coalesce(
            select(row.tries + 1).where(row.event_id == event.id, row.digest == digest).scalar_subquery(), 1
        )
        await session.execute(new.on_conflict_do_update(index_elements=[row.event_id], set_=again | {"tries": tries}))


async def claimed(session: AsyncSession, run_id: UUID) -> list[CalendarEventRow]:
    """Those this run is to make, that nothing deleted since."""
    query = (
        select(CalendarEventRow)
        .join(MeetingNotesRow, MeetingNotesRow.event_id == CalendarEventRow.id)
        .where(MeetingNotesRow.run_id == run_id, MeetingNotesRow.notes.is_(None))
        .order_by(CalendarEventRow.starts_at, CalendarEventRow.id)
    )
    return list((await session.execute(query)).scalars())


async def give_back(session: AsyncSession, run_id: UUID, event_ids: Sequence[UUID]) -> None:
    """Never tried: what stopped the run wasn't theirs."""
    row = MeetingNotesRow
    these = row.run_id == run_id, row.event_id.in_(event_ids)
    await session.execute(update(row).where(*these).values(tries=row.tries - 1))
