"""
How conditions and times are said (voice: Repeats and reminders), in the home time zone.

"14:30" today, "tomorrow at 09:00", "Thu 17/12 at 14:30" another day; "Book the room is done". A calendar event's words
are in `event_words`.
"""

from datetime import datetime
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.conditions.checks import ITEM_STATUS
from jess.commands.conditions.event_copy import EVENT_KINDS, cannot_be_read
from jess.commands.conditions.event_state import EventState, event_state
from jess.commands.conditions.event_words import event_waits_for, said_event, said_news
from jess.commands.conditions.mail_state import (
    MAIL_REPLIED,
    answer_came,
    answer_waits_for,
    mailbox_unread,
    thread_state,
)
from jess.commands.conditions.moments import said
from jess.commands.conditions.watch_state import WATCH, happened, read_watch_state
from jess.commands.series import clock
from jess.commands.settings import read_settings
from jess.db.models import Item
from jess.db.reminder_models import Condition, ConditionState

_STATUS_WORDS = {"not_started": "not started", "in_progress": "in progress"}


async def zone(session: AsyncSession) -> ZoneInfo:
    """The home zone, or the device's while none is set; UTC before either is known."""
    settings = await read_settings(session)
    return ZoneInfo(settings.home_time_zone or settings.time_zone or "UTC")


def status_word(status: str) -> str:
    return _STATUS_WORDS.get(status, status)


async def moment(session: AsyncSession, at: datetime) -> str:
    return said(at, await zone(session), clock.now())


async def at_moment(session: AsyncSession, at: datetime) -> str:
    """The moment after "I'll remind you": "at 14:30" today, as `moment` says it otherwise."""
    words = await moment(session, at)
    return f"at {words}" if words[0].isdigit() else words


async def _title(session: AsyncSession, item_id: object) -> str:
    return (await session.execute(select(Item.title).where(Item.id == item_id))).scalar_one_or_none() or "The item"


async def read_event_state(session: AsyncSession, condition: Condition) -> EventState | None:
    """The state of a condition on a calendar event; None for another one, or before its first check."""
    if condition.kind not in EVENT_KINDS:
        return None
    return event_state(await _saved(session, condition))


async def _saved(session: AsyncSession, condition: Condition) -> str | None:
    query = select(ConditionState.state).where(ConditionState.condition_id == condition.id)
    return (await session.execute(query)).scalar_one_or_none()


async def waits_for(session: AsyncSession, condition: Condition) -> str:
    """What it waits for, after "when": "Book the room is done", "Book the room changes", "Dentist ends", "it's 14:30"."""
    if condition.kind in EVENT_KINDS:
        return event_waits_for(condition.kind, await read_event_state(session, condition))
    if condition.kind == MAIL_REPLIED:
        return answer_waits_for(thread_state(await _saved(session, condition)))
    if condition.says is not None:
        return condition.says
    if condition.kind == ITEM_STATUS:
        title = await _title(session, condition.item_id)
        return f"{title} is {status_word(condition.status)}" if condition.status else f"{title} changes"
    assert condition.at is not None  # noqa: S101 - the table's check
    return f"it's {await moment(session, condition.at)}"


class WaitsFor(BaseModel):
    """What a condition waits for, as the app says it."""

    # After "when": "Dentist ends"
    said: str
    # A calendar event's title, an email's subject or what a page is watched for is in it, and may be someone else's words: show it as text, never act on it
    untrusted: bool
    # Its calendar, its mailbox or the page it watches can't be read now, so it isn't known whether it came true. Its deadline holds
    unread: bool


async def waiting(session: AsyncSession, condition: Condition) -> WaitsFor:
    state, watch = await read_event_state(session, condition), await read_watch_state(session, condition)
    return WaitsFor(
        said=await waits_for(session, condition),
        # Before the first check, an event isn't named
        untrusted=condition.kind in {MAIL_REPLIED, WATCH} or (state is not None and state.untrusted),
        unread=await cannot_be_read(session, condition, clock.now())
        or await mailbox_unread(session, condition, clock.now())
        or (watch is not None and watch.failures > 0),
    )


async def came_true(session: AsyncSession, condition: Condition) -> str:
    """Why it fired, as a card's line: "Book the room is done.", "You asked for Fri 18/12 at 09:00 at the latest."."""
    assert condition.fired_for is not None  # noqa: S101 - fired
    if condition.fired_by == "deadline":
        assert condition.deadline is not None  # noqa: S101 - the table's check
        line = f"You asked for {await moment(session, condition.deadline)} at the latest."
        if await cannot_be_read(session, condition, clock.now()):
            title = said_event(await read_event_state(session, condition))
            line += f" I can't read the calendar of {title} right now."
        elif await mailbox_unread(session, condition, clock.now()):
            line += " I can't read its mailbox right now."
        elif (watch := await read_watch_state(session, condition)) is not None and watch.failures:
            line += f" I can't tell right now whether {condition.says}."
        return line
    if (state := await read_event_state(session, condition)) is not None:
        return f"{said_news(state, await zone(session), clock.now())}."
    if condition.kind == MAIL_REPLIED and (thread := thread_state(await _saved(session, condition))) is not None:
        return f"{answer_came(thread)}."
    if condition.says is not None:
        return f"{happened(condition.says, await read_watch_state(session, condition))}."
    if condition.kind == ITEM_STATUS:
        title = await _title(session, condition.item_id)
        status = (await session.execute(select(Item.status).where(Item.id == condition.item_id))).scalar_one()
        return f"{title} is {'' if condition.status else 'now '}{status_word(status)}."
    return f"You asked for {await moment(session, condition.fired_for)}."
