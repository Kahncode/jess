"""
Whether due dates further out still fit (tech §3.5): only a check, by days, with nothing placed.

Each task due after the weeks planned, also one that comes or was moved after them, takes its time from the first free
days it may use, the one due first before the others. A day has the free time of your calendars, and no more work and
meetings than your daily limit, nor more work than a day you travel on has. What you usually get done is left out: it gives way, so a task over it still fits.
"""

from collections.abc import Collection, Iterable
from datetime import date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from jess.commands.planning.gathering import Gathered
from jess.commands.scheduling.spans import Span as Moments
from jess.commands.scheduling.spans import days_of, meeting, merged, without
from jess.commands.series.rules import comes_at
from jess.solver import Plan
from jess.solver.types import Limit, Span, Task

_DAY, _WHOLE_DAY = timedelta(days=1), 24 * 60


def _by_day(ranges: Iterable[Moments], zone: ZoneInfo) -> dict[date, list[Moments]]:
    """The part of each range on each day where you are."""
    found: dict[date, list[Moments]] = {}
    for each in ranges:
        for day in days_of(each, zone):
            starts_at = max(each.starts_at, comes_at(day, None, zone))
            ends_at = min(each.ends_at, comes_at(day + _DAY, None, zone))
            if starts_at < ends_at:
                found.setdefault(day, []).append(Moments(starts_at, ends_at))
    return found


def _minutes(span: Moments) -> int:
    return int((span.ends_at - span.starts_at).total_seconds()) // 60


def _is_day(span: Span) -> bool:
    # One of 23 hours, when the clocks change
    return span.ends_at - span.starts_at >= timedelta(hours=23)


class _Days:
    """What each day after the weeks planned still has room for."""

    def __init__(self, gathered: Gathered) -> None:
        yours = [each for each in gathered.week.rules if each.id in gathered.origins]
        limits = [each for each in yours if isinstance(each, Limit) and each.tasks is None and each.minutes]
        # The limits of a whole day: one on the evening says nothing of the others
        whole = [
            each.minutes
            for each in limits
            if each.minutes and each.counts_meetings and any(_is_day(span) for span in each.spans)
        ]
        self._most = min([*whole, _WHOLE_DAY])
        self._zone = gathered.horizon.zone
        self._from = gathered.week.period.ends_at
        meetings = (Moments(each.starts_at, each.ends_at) for each in gathered.week.busy if each.is_meeting)
        self._left = {
            day: max(0, self._most - sum(_minutes(each) for each in found))
            for day, found in _by_day(meetings, self._zone).items()
        }
        # Of the tasks alone: those of the days you travel on
        for limit, span in ((one, span) for one in limits if not one.counts_meetings for span in one.spans):
            day = span.starts_at.astimezone(self._zone).date()
            self._left[day] = min(self._left.get(day, self._most), limit.minutes or 0)
        self._taken: tuple[Moments, ...] = ()

    def take(self, task: Task, minutes: int, due: datetime) -> bool:
        """Whether the days before it is due have room for it, which is then taken."""
        after = meeting(
            tuple(Moments(each.starts_at, each.ends_at) for each in task.allowed), (Moments(self._from, due),)
        )
        wanted, taken = minutes, []
        for day, free in sorted(_by_day(without(after, self._taken), self._zone).items()):
            left = min(wanted, self._left.get(day, self._most))
            if not task.splittable and left < minutes:
                continue
            for each in (each for each in free if task.splittable or _minutes(each) >= minutes):
                part = min(left, _minutes(each))
                taken.append((day, Moments(each.starts_at, each.starts_at + timedelta(minutes=part))))
                left, wanted = left - part, wanted - part
            if wanted <= 0:
                break
        if wanted > 0:
            return False
        for day, each in taken:
            self._left[day] = self._left.get(day, self._most) - _minutes(each)
        self._taken = merged((*self._taken, *(each for _, each in taken if each.starts_at < each.ends_at)))
        return True


def due_at_risk(gathered: Gathered, plan: Plan, until: datetime) -> tuple[UUID, ...]:
    """The tasks due after the weeks planned, and by `until`, that no longer fit before then."""
    left = {each.task_id: each.minutes or 0 for each in plan.not_placed}
    after = gathered.week.period.ends_at
    to_do = [(each, left.get(each.id, 0)) for each in gathered.week.tasks]
    to_do += [(each, each.minutes or 0) for each in gathered.further]
    due = [(each.due, each, minutes) for each, minutes in to_do if each.due is not None and after < each.due <= until]
    days = _Days(gathered)
    late = [
        task.id
        for at, task, minutes in sorted(due, key=lambda each: (each[0], each[1].id))
        if minutes > 0 and not days.take(task, minutes, at)
    ]
    return tuple(sorted(late))


def changed_flags(flagged: Collection[UUID], late: Collection[UUID]) -> dict[UUID, bool]:
    """The items whose flag changes, with what it becomes."""
    return dict.fromkeys(set(late) - set(flagged), True) | dict.fromkeys(set(flagged) - set(late), False)
