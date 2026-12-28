"""The words every line and card about the plan shares: a day, a moment, a title, and what moves where."""

from collections.abc import Sequence
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from jess.commands.planning.offers import OfferedMove

MOVE, LEAVE = "move", "leave"
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_TITLE = 60


def day_words(at: datetime, zone: ZoneInfo, now: datetime) -> str:
    """As "today", "Thursday", or "Thu 31/12" once that isn't in the next six days."""
    day, today = at.astimezone(zone).date(), now.astimezone(zone).date()
    if day == today:
        return "today"
    name = DAYS[day.weekday()]
    return name if today < day < today + timedelta(days=7) else f"{name[:3]} {day:%d/%m}"


def moment_words(at: datetime, zone: ZoneInfo, now: datetime) -> str:
    return f"{day_words(at, zone, now)} {at.astimezone(zone):%H:%M}"


def named(title: str) -> str:
    """An item's title in quotes, cut to what a card's question holds."""
    title = " ".join(title.split())
    return f'"{title if len(title) <= _TITLE else title[: _TITLE - 1].rstrip() + "…"}"'


def markdown(text: str) -> str:
    """A title of yours in a card's line is text: nothing in it is a tag."""
    return text.replace("<", "&lt;")


def moves_line(moves: Sequence[OfferedMove], zone: ZoneInfo, now: datetime) -> str:
    """As "Quote" to Friday 10:00, "Outline" to Friday 11:00."""
    said = [f"{named(each.title)} to {moment_words(each.now.starts_at, zone, now)}" for each in moves if each.now]
    return ", ".join(said)
