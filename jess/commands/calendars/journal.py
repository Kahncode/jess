"""
The journal of the writes (`calendar_writes`): each is noted, in a transaction of its own, before the provider hears of it.

So whatever stops Jess in between, the next one finds what was under way (`settling`). One set is written at a time,
under a lock that its transaction holds until it ends.
"""

import uuid
from collections.abc import AsyncIterator, Iterable, Mapping, Sequence
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import insert, select, text, tuple_, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from jess.commands.calendars.writes import Noted, WritableCalendar
from jess.db.calendar_write_models import CalendarWrite
from jess.db.user import require_user, set_user
from jess.providers.writing import EventContent

# When to look at a set that nobody ended. The lock says for sure whether someone is still at it
CHECK_AFTER = timedelta(minutes=5)
_LOCK = "hashtextextended('calendar-writes:' || jess_user_id(), 0)"


@asynccontextmanager
async def beside(session: AsyncSession) -> AsyncIterator[AsyncSession]:
    """
    A transaction beside the session's, for the same user: what it writes stays whatever becomes of the session's.

    The session's transaction holds off the update pause for both, so the caller first checks that it may write
    (`refuse_while_read_only`): waiting for the pause here too could wait forever.
    """
    if not isinstance(engine := session.bind, AsyncEngine):
        msg = "The session has no engine to open a transaction on"
        raise TypeError(msg)
    user = await require_user(session)
    async with AsyncSession(engine, expire_on_commit=False) as own, own.begin():
        await set_user(own, user)
        yield own


async def lock_writes(session: AsyncSession) -> None:
    await session.execute(text(f"SELECT pg_advisory_xact_lock({_LOCK})"))


async def try_lock_writes(session: AsyncSession) -> bool:
    """Whether nobody is writing. The lock is then this transaction's."""
    return bool((await session.execute(text(f"SELECT pg_try_advisory_xact_lock({_LOCK})"))).scalar_one())


async def note(session: AsyncSession, writes: Sequence[Noted], now: datetime) -> UUID:
    """Note a set that is about to be written, for good. Its id."""
    set_id = uuid.uuid7()
    async with beside(session) as own:
        user = await require_user(own)
        rows = [_row(write, user, set_id, position, now) for position, write in enumerate(writes)]
        await own.execute(insert(CalendarWrite), rows)
    return set_id


async def note_yours(
    session: AsyncSession, change_set_id: UUID, writes: Sequence[tuple[Noted, str | None]], now: datetime
) -> None:
    """
    Changes made already that a change set recorded, each with its version after it: yours at the provider, or an effect's.

    Noted as done, so undoing the change set puts the events back as it does for Jess's own writes.
    """
    user, set_id = await require_user(session), uuid.uuid7()
    rows = [
        _row(write, user, set_id, position, now) | {"state": "done", "change_set_id": change_set_id, "etag_after": etag}
        for position, (write, etag) in enumerate(writes)
    ]
    await session.execute(insert(CalendarWrite), rows)


def _row(write: Noted, user: UUID, set_id: UUID, position: int, now: datetime) -> dict[str, Any]:
    return {
        "id": write.id,
        "user_id": user,
        "set_id": set_id,
        "position": position,
        "state": "open",
        "account_id": write.calendar.account_id,
        "calendar_id": write.calendar.external_id,
        "main": write.calendar.main,
        "yours": write.calendar.yours,
        "event_id": write.event_id,
        "before": _json(write.before),
        "after": _json(write.after),
        "etag_before": write.etag_before,
        "check_at": now + CHECK_AFTER,
    }


async def is_open(session: AsyncSession, set_id: UUID) -> bool:
    """Whether nobody settled the set since it was noted. Asked under the lock."""
    query = select(CalendarWrite.id).where(CalendarWrite.set_id == set_id, CalendarWrite.state == "open").limit(1)
    return (await session.execute(query)).first() is not None


async def close_done(
    session: AsyncSession, change_set_id: UUID, etags: Mapping[UUID, str | None], now: datetime
) -> None:
    """
    `etags`: each write's version after it. In the transaction of the change set that holds them.

    An earlier write of the same events that is still open ends too: they were read since, at a version Jess knew, and
    settling it would take this one back.
    """
    for write_id, etag in etags.items():
        values = {"state": "done", "change_set_id": change_set_id, "etag_after": etag}
        await session.execute(update(CalendarWrite).where(CalendarWrite.id == write_id).values(**values))
    events = select(CalendarWrite.calendar_id, CalendarWrite.event_id).where(CalendarWrite.id.in_(list(etags)))
    same = tuple_(CalendarWrite.calendar_id, CalendarWrite.event_id).in_(events)
    earlier = update(CalendarWrite).where(same, CalendarWrite.state == "open")
    await session.execute(earlier.values(state="taken_back", check_at=now + CHECK_AFTER))


async def version_follows(
    session: AsyncSession, calendar_id: str, event_id: str, before: str | None, etag: str | None
) -> None:
    """
    The event says again what it said at the version `before`, put back by Jess, and is now at `etag`.

    The write that left `before` takes it as its own, so it can still be undone.
    """
    if before is None or etag is None:
        return
    same = (CalendarWrite.calendar_id == calendar_id) & (CalendarWrite.event_id == event_id)
    left_it = update(CalendarWrite).where(same, CalendarWrite.etag_after == before)
    await session.execute(left_it.values(etag_after=etag))


async def close(session: AsyncSession, states: Mapping[UUID, str], now: datetime) -> None:
    """
    End writes that weren't recorded, or leave one open to be checked again.

    `check_at` follows: a write settled long after it was noted may be in the copy of the calendar until its next read.
    """
    for write_id, state in states.items():
        values = {"state": state, "check_at": now + CHECK_AFTER}
        await session.execute(update(CalendarWrite).where(CalendarWrite.id == write_id).values(**values))


async def written_by(session: AsyncSession, change_set_id: UUID) -> list[CalendarWrite]:
    """In the order they were made: a run's turn writes several sets, and may write one event more than once."""
    query = select(CalendarWrite).where(CalendarWrite.change_set_id == change_set_id)
    query = query.order_by(CalendarWrite.set_id, CalendarWrite.position)
    return list((await session.execute(query.execution_options(populate_existing=True))).scalars())


async def writes_of(session: AsyncSession, calendar_id: str, event_id: str, after: UUID | None) -> list[CalendarWrite]:
    """The writes of an event later than `after`, in their order, and any earlier one that wasn't recorded."""
    query = select(CalendarWrite).where(CalendarWrite.calendar_id == calendar_id, CalendarWrite.event_id == event_id)
    if after is not None:
        query = query.where((CalendarWrite.id > after) | (CalendarWrite.state != "done"))
    query = query.order_by(CalendarWrite.id).execution_options(populate_existing=True)
    return list((await session.execute(query)).scalars())


async def open_writes(session: AsyncSession, now: datetime) -> list[Noted]:
    """Those to check, the last written first."""
    query = (
        select(CalendarWrite)
        .where(CalendarWrite.state == "open", CalendarWrite.check_at <= now)
        .order_by(CalendarWrite.set_id.desc(), CalendarWrite.position.desc())
        .execution_options(populate_existing=True)
    )
    return [noted(row) for row in (await session.execute(query)).scalars()]


async def check_later(session: AsyncSession, ids: Iterable[UUID], now: datetime) -> None:
    later = update(CalendarWrite).where(CalendarWrite.id.in_(list(ids))).values(check_at=now + CHECK_AFTER)
    await session.execute(later)


def noted(row: CalendarWrite) -> Noted:
    calendar = WritableCalendar(row.account_id, row.calendar_id, row.main, row.yours)
    return Noted(row.id, calendar, row.event_id, _content(row.before), _content(row.after), row.etag_before)


def _json(content: EventContent | None) -> dict[str, Any] | None:
    return None if content is None else content.model_dump(mode="json")


def _content(saved: dict[str, Any] | None) -> EventContent | None:
    return None if saved is None else EventContent.model_validate(saved)
