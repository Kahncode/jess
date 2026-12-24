"""
How a condition on a calendar event is said.

"Dentist ends" before; then "Dentist has ended", "Dentist was cancelled or deleted", or what changed: "Dentist moved to
Thu 17/12 at 14:30 and is now at Rue Haute 5".
"""

from datetime import date, datetime
from zoneinfo import ZoneInfo

from jess.commands.conditions.event_copy import EVENT_ENDED
from jess.commands.conditions.event_state import EventState, News, Seen
from jess.commands.conditions.moments import said, said_day

_NO_TITLE = "The event"


def said_event(state: EventState | None) -> str:
    return (state.seen.title if state and state.seen else "") or _NO_TITLE


def event_waits_for(kind: str, state: EventState | None) -> str:
    return f"{said_event(state)} {'ends' if kind == EVENT_ENDED else 'changes'}"


def said_news(state: EventState, home: ZoneInfo, now: datetime) -> str:
    """Why it fired. An event with a new title is named by the one you knew."""
    title = (state.before.title if state.before else "") or _NO_TITLE
    if state.seen is None or News.GONE in state.news:
        return f"{title} was cancelled or deleted"
    if News.ENDED in state.news:
        return f"{title} has ended"
    parts = [_part(news, state.seen, state.before or state.seen, home, now) for news in state.news]
    return f"{title} {' and '.join([', '.join(parts[:-1]), parts[-1]] if len(parts) > 1 else parts)}"


def _part(news: News, seen: Seen, before: Seen, home: ZoneInfo, now: datetime) -> str:
    match news:
        case News.TIME:
            return _new_time(seen, before, home, now)
        case News.PLACE:
            return f"is now at {seen.place}" if seen.place else "no longer has a place"
        case News.TITLE:
            return f"is now called {seen.title}" if seen.title else "no longer has a title"
        case _:
            return f"is now {seen.status.value}"


def _new_time(seen: Seen, before: Seen, home: ZoneInfo, now: datetime) -> str:
    today: date = now.astimezone(home).date()
    if seen.starts_on is not None and seen.ends_on is not None:
        if seen.starts_on != before.starts_on:
            return f"moved to {said_day(seen.starts_on, today)}"
        return f"now ends before {said_day(seen.ends_on, today)}"
    assert seen.starts_at is not None  # noqa: S101 - at times, or on whole days
    assert seen.ends_at is not None  # noqa: S101
    if seen.starts_at != before.starts_at:
        return f"moved to {said(seen.starts_at, home, now)}"
    return f"now ends {_at(said(seen.ends_at, home, now))}"


def _at(moment: str) -> str:
    return f"at {moment}" if moment[0].isdigit() else moment
