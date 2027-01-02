"""
When you are back from time off (tech §3.11): the return briefing comes then, in place of the morning brief. Pure.

It is the first time of its schedule with what was off no longer so. After time off work, on a day with work: what waited
there is for Monday, not for Saturday's brief.
"""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from jess.commands.routines.schedule import Schedule, YourHours
from jess.commands.scheduling.spans import Span
from jess.commands.series.rules import comes_at
from jess.commands.time_off.away import Away

_JUST_BEFORE = timedelta(microseconds=1)
_DAY = timedelta(days=1)
# Further back, whatever it held was told long ago
_STALE = timedelta(days=30)
_MOST_TIMES = 400


@dataclass(frozen=True)
class Return:
    at: datetime
    # When the first of what ended began, and the last of it ended
    since: datetime
    until: datetime
    spaces: frozenset[UUID]


def first_back(
    hours: YourHours, schedule: Schedule, away: Away, about: Collection[UUID], ends_at: datetime
) -> datetime | None:
    """The first time of the schedule once the time off of these spaces, or of everything, that ends then is over."""
    for_work = bool(about) and away.work.issuperset(about) and any(each.work for each in hours.windows)
    at: datetime | None = ends_at - _JUST_BEFORE
    for _ in range(_MOST_TIMES):
        if (at := hours.next_time(schedule, at)) is None:
            return None
        if away.is_off(at, about):
            continue
        if not for_work or any(work for _, work in hours.on(at.astimezone(hours.zone).date())):
            return at
    return None


def returns(hours: YourHours, schedule: Schedule, away: Away, now: datetime) -> list[Return]:
    """The earliest first. What ends before the same morning is one return."""
    found: dict[datetime, Return] = {}
    for space_id, spans in away.off.by_space.items():
        for span in spans:
            if span.ends_at < now - _STALE:
                continue
            if (at := first_back(hours, schedule, away, (space_id,), span.ends_at)) is None:
                continue
            was = found.get(at, Return(at, span.starts_at, span.ends_at, frozenset()))
            first, last = min(was.since, span.starts_at), max(was.until, span.ends_at)
            found[at] = Return(at, first, last, was.spaces | {space_id})
    return [found[at] for at in sorted(found)]


def last_come(found: list[Return], now: datetime) -> Return | None:
    """The last whose morning has come: two spaces off until the same day may be back on different ones."""
    return next((each for each in reversed(found) if each.at <= now), None)


def day_of(at: datetime, hours: YourHours) -> Span:
    day = at.astimezone(hours.zone).date()
    return Span(comes_at(day, None, hours.zone), comes_at(day + _DAY, None, hours.zone))
