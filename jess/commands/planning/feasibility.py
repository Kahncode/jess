"""
Whether due dates further out still fit (tech §3.5): only a check, by days, with nothing placed.

Each task due after the weeks planned takes its time from the first free days it may use, the one due first before the
others. A day has the free time of your calendars, and no more work and meetings than your daily limit.
"""

from collections.abc import Collection, Iterable
from datetime import date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from jess.commands.planning.gathering import Gathered
from jess.commands.scheduling.spans import Span as Moments
from jess.commands.scheduling.spans import days_of
from jess.commands.series.rules import comes_at
from jess.solver import Plan
from jess.solver.types import Limit, Span, Task

_DAY, _WHOLE_DAY = timedelta(days=1), 24 * 60


def _by_day(ranges: Iterable[Span], zone: ZoneInfo) -> dict[date, list[int]]:
    """The minutes of each range, on each day where you are."""
    found: dict[date, list[int]] = {}
    for each in ranges:
        for day in days_of(Moments(each.starts_at, each.ends_at), zone):
            starts_at = max(each.starts_at, comes_at(day, None, zone))
            ends_at = min(each.ends_at, comes_at(day + _DAY, None, zone))
            if starts_at < ends_at:
                found.setdefault(day, []).append(int((ends_at - starts_at).total_seconds()) // 60)
    return found


def _is_day(span: Span) -> bool:
    # One of 23 hours, when the clocks change
    return span.ends_at - span.starts_at >= timedelta(hours=23)


class _Days:
    """What each day after the weeks planned still has room for."""

    def __init__(self, gathered: Gathered) -> None:
        limits = [
            each for each in gathered.week.rules if isinstance(each, Limit) and each.tasks is None and each.minutes
        ]
        # The limits of a whole day: one on the evening says nothing of the others
        whole = [each.minutes for each in limits if each.minutes and any(_is_day(span) for span in each.spans)]
        self._most = min([*whole, _WHOLE_DAY])
        self._zone = gathered.horizon.zone
        self._from = gathered.week.period.ends_at
        meetings = _by_day((each for each in gathered.week.busy if each.is_meeting), self._zone)
        self._left = {day: max(0, self._most - sum(minutes)) for day, minutes in meetings.items()}

    def take(self, task: Task, minutes: int, due: datetime) -> bool:
        """Whether the days before it is due have room for it, which is then taken."""
        after = [
            Span(starts_at=max(each.starts_at, self._from), ends_at=min(each.ends_at, due))
            for each in task.allowed
            if max(each.starts_at, self._from) < min(each.ends_at, due)
        ]
        wanted, taken = minutes, {}
        for day, free in sorted(_by_day(after, self._zone).items()):
            left = self._left.get(day, self._most)
            if not task.splittable and (max(free) < minutes or left < minutes):
                continue
            taken[day] = min(wanted, left, sum(free))
            wanted -= taken[day]
            if wanted <= 0:
                break
        if wanted > 0:
            return False
        for day, used in taken.items():
            self._left[day] = self._left.get(day, self._most) - used
        return True


def due_at_risk(gathered: Gathered, plan: Plan, until: datetime) -> tuple[UUID, ...]:
    """The tasks due after the weeks planned, and by `until`, that no longer fit before then."""
    left = {each.task_id: each.minutes or 0 for each in plan.not_placed}
    after = gathered.week.period.ends_at
    due = [(each.due, each) for each in gathered.week.tasks if each.due is not None and after < each.due <= until]
    days = _Days(gathered)
    late = [
        task.id
        for at, task in sorted(due, key=lambda each: (each[0], each[1].id))
        if left.get(task.id, 0) > 0 and not days.take(task, left[task.id], at)
    ]
    return tuple(sorted(late))


def changed_flags(flagged: Collection[UUID], late: Collection[UUID]) -> dict[UUID, bool]:
    """The items whose flag changes, with what it becomes."""
    return dict.fromkeys(set(late) - set(flagged), True) | dict.fromkeys(set(flagged) - set(late), False)
