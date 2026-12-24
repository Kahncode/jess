"""
The checks on a calendar event (tech §3.3): it ended, or it changed.

Both read the copy of the calendars, never the provider, and only while it can be relied on: one that can't be read, or
wasn't for a while, leaves the condition waiting, never firing on old data.

- `events.ended`: fires once the event's end has passed, as a read made after that end says it. Moved, it waits for the
  new end; cancelled or deleted, it fires at once, saying so.
- `events.changed`: fires when its time, place, title or status isn't the one seen last, or it was cancelled or deleted.
  Jess's own writes don't count: each one is in the journal (`calendar_writes`) with what the event said before and
  after, so what is left once they are followed is someone else's.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars import journal
from jess.commands.calendars.days import zone_or_utc
from jess.commands.calendars.reading import MARGIN
from jess.commands.conditions.event_copy import EVENT_CHANGED, EVENT_ENDED, EventCopy, copy_of
from jess.commands.conditions.event_state import NEVER_SEEN, EventState, News, Seen, event_state
from jess.commands.conditions.registry import Check, Checked, register_check
from jess.db.calendar_models import CalendarEventRow
from jess.db.calendar_write_models import CalendarWrite
from jess.db.reminder_models import Condition
from jess.providers.events import EventStatus


async def _writes(session: AsyncSession, condition: Condition, state: EventState | None) -> list[CalendarWrite]:
    assert condition.calendar_id is not None  # noqa: S101 - the table's check
    assert condition.event_id is not None  # noqa: S101
    return await journal.writes_of(session, condition.calendar_id, condition.event_id, state.write if state else None)


def _under_way(writes: list[CalendarWrite], read_at: datetime) -> bool:
    """Whether the copy may hold what a write left that wasn't recorded: not ended yet, or just taken back."""
    return any(
        write.state == "open" or (write.state != "done" and write.check_at + journal.CHECK_AFTER > read_at)
        for write in writes
    )


def _in_copy(writes: list[CalendarWrite], copy: EventCopy) -> Iterator[CalendarWrite]:
    """Jess's recorded writes that the copy holds already, in their order."""
    for write in writes:
        if write.state != "done":
            continue
        assert copy.read_at is not None  # noqa: S101 - its calendar was read
        noted_at = write.check_at - journal.CHECK_AFTER
        if noted_at >= copy.read_at or (copy.event and copy.event.etag == write.etag_before):
            return
        if copy.event is None and write.before is None and copy.read_at <= write.check_at:
            return  # made, or brought back, about when the calendar was read
        yield write
        if copy.event and copy.event.etag == write.etag_after:
            return


def _first(event: CalendarEventRow, writes: list[CalendarWrite], copy: EventCopy) -> EventState:
    seen = list(_in_copy(writes, copy)) if copy.read_at else []
    return EventState.of(event, seen[-1].id if seen else None)


def _keep(state: EventState, *, fire: bool = False) -> Checked:
    return Checked(fire=fire, state=state.model_dump_json())


async def _only_grew_old(session: AsyncSession, seen: Seen, copy: EventCopy) -> bool:
    """The copy starts 30 days back: an event that ended before that is no longer in it, and wasn't deleted."""
    if copy.covers_from is None:
        return False
    return seen.end(await zone_or_utc(session)) <= copy.covers_from + MARGIN


async def event_ended(session: AsyncSession, condition: Condition, saved: str | None, now: datetime) -> Checked:
    copy, state = await copy_of(session, condition, now), event_state(saved)
    if state is None and copy.event is not None:
        state = EventState.of(copy.event)
    if not copy.known or copy.read_at is None or _under_way(await _writes(session, condition, state), copy.read_at):
        return Checked(fire=False, state=state.model_dump_json() if state else None)
    if copy.event is None:
        state = state or NEVER_SEEN
        old = state.seen is not None and await _only_grew_old(session, state.seen, copy)
        return _keep(state.fired([News.ENDED if old else News.GONE]), fire=True)
    state = EventState.of(copy.event)
    assert state.seen is not None  # noqa: S101 - just seen
    # A read made before its end can't say that it wasn't made longer since
    if state.seen.end(await zone_or_utc(session)) <= min(now, copy.read_at):
        return _keep(state.fired([News.ENDED]), fire=True)
    return _keep(state)


@dataclass
class _Followed:
    """The event as it would be with Jess's writes alone, and what someone else changed between them."""

    # None: Jess deleted it
    seen: Seen | None
    news: set[News]
    write: CalendarWrite | None = None


def _follow(seen: Seen, writes: Iterator[CalendarWrite]) -> _Followed:
    followed, last = _Followed(seen, set()), seen
    for write in writes:
        content = journal.noted(write)
        if content.before is not None and followed.seen is not None:
            followed.news |= Seen.of(content.before, last.status).news_since(followed.seen)
        if content.after is not None:
            last = Seen.of(content.after, EventStatus.CONFIRMED)
        followed.seen = last if content.after is not None else None
        followed.write = write
    return followed


async def event_changed(session: AsyncSession, condition: Condition, saved: str | None, now: datetime) -> Checked:
    copy, state = await copy_of(session, condition, now), event_state(saved)
    writes = await _writes(session, condition, state)
    if state is None and copy.event is not None:
        return _keep(_first(copy.event, writes, copy))
    if not copy.known or copy.read_at is None or _under_way(writes, copy.read_at):
        return Checked(fire=False, state=saved)
    if state is None or state.seen is None:
        return _keep(NEVER_SEEN.fired([News.GONE]), fire=True)
    followed = _follow(state.seen, _in_copy(writes, copy))
    if copy.event is None:
        # Deleted by Jess, it may still be put back: the state stays, to follow that too
        by_jess = followed.seen is None and not followed.news
        fire = not by_jess and not await _only_grew_old(session, state.seen, copy)
        return _keep(state.fired([News.GONE]) if fire else state, fire=fire)
    if copy.event.etag == state.etag:
        return _keep(state)
    return _compared(state, copy.event, followed)


def _compared(state: EventState, event: CalendarEventRow, followed: _Followed) -> Checked:
    """Whether the event now says something that Jess didn't write."""
    assert state.seen is not None  # noqa: S101 - what `followed` starts from
    current = EventState.of(event, followed.write.id if followed.write else state.write)
    assert current.seen is not None  # noqa: S101 - just seen
    news = followed.news
    if followed.write is None or followed.write.etag_after != event.etag:
        news |= current.seen.news_since(followed.seen or state.seen)
    return _keep(current.fired(news, state), fire=True) if news else _keep(current)


register_check(Check(name=EVENT_ENDED, interval=timedelta(minutes=1), run=event_ended))
register_check(Check(name=EVENT_CHANGED, interval=timedelta(minutes=1), run=event_changed))
