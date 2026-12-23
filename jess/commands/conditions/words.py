"""
How conditions and times are said (voice: Repeats and reminders), in the home time zone.

"14:30" today, "tomorrow at 09:00", "Thu 17/12 at 14:30" another day; "Book the room is done".
"""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.conditions.checks import ITEM_STATUS
from jess.commands.series import clock
from jess.commands.settings import read_settings
from jess.db.models import Item
from jess.db.reminder_models import Condition

_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
_STATUS_WORDS = {"not_started": "not started", "in_progress": "in progress"}


async def zone(session: AsyncSession) -> ZoneInfo:
    """The home zone, or the device's while none is set; UTC before either is known."""
    settings = await read_settings(session)
    return ZoneInfo(settings.home_time_zone or settings.time_zone or "UTC")


def status_word(status: str) -> str:
    return _STATUS_WORDS.get(status, status)


def said(at: datetime, home: ZoneInfo, now: datetime) -> str:
    """The moment as said: "14:30" today, "tomorrow at 09:00", "Thu 17/12 at 14:30"."""
    local, today = at.astimezone(home), now.astimezone(home).date()
    if local.date() == today:
        return f"{local:%H:%M}"
    if local.date() == today + timedelta(days=1):
        return f"tomorrow at {local:%H:%M}"
    return f"{_DAYS[local.weekday()]} {local:%d/%m} at {local:%H:%M}"


async def moment(session: AsyncSession, at: datetime) -> str:
    return said(at, await zone(session), clock.now())


async def at_moment(session: AsyncSession, at: datetime) -> str:
    """The moment after "I'll remind you": "at 14:30" today, as `moment` says it otherwise."""
    words = await moment(session, at)
    return f"at {words}" if words[0].isdigit() else words


async def _title(session: AsyncSession, item_id: object) -> str:
    return (await session.execute(select(Item.title).where(Item.id == item_id))).scalar_one_or_none() or "The item"


async def waits_for(session: AsyncSession, condition: Condition) -> str:
    """What it waits for, after "when": "Book the room is done", "Book the room changes", "it's 14:30"."""
    if condition.kind == ITEM_STATUS:
        title = await _title(session, condition.item_id)
        return f"{title} is {status_word(condition.status)}" if condition.status else f"{title} changes"
    assert condition.at is not None  # noqa: S101 - the table's check
    return f"it's {await moment(session, condition.at)}"


async def came_true(session: AsyncSession, condition: Condition) -> str:
    """Why it fired, as a card's line: "Book the room is done.", "You asked for Fri 18/12 at 09:00 at the latest."."""
    assert condition.fired_for is not None  # noqa: S101 - fired
    if condition.fired_by == "deadline":
        assert condition.deadline is not None  # noqa: S101 - the table's check
        return f"You asked for {await moment(session, condition.deadline)} at the latest."
    if condition.kind == ITEM_STATUS:
        title = await _title(session, condition.item_id)
        status = (await session.execute(select(Item.status).where(Item.id == condition.item_id))).scalar_one()
        return f"{title} is {'' if condition.status else 'now '}{status_word(status)}."
    return f"You asked for {await moment(session, condition.fired_for)}."
