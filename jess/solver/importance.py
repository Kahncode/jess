"""
Which work matters most (tech §3.6): what would miss its due date, then the objectives, then the rest.

Each level matters more than all those after it together. Within one, work counts by its priority and its slack: the
time left until it must start.

Going over a limit that gives way only for urgent work (D205) has its place among them: after the work it may be for, and
before all that is left out rather than put over it.
"""

from dataclasses import dataclass, replace
from uuid import UUID

from jess.solver.grid import STEP_MINUTES, step_before
from jess.solver.types import Objective, Priority, Why
from jess.solver.work import Load

# What can't be in time any more still comes before the objectives
LATE_LEVEL = 1
# Over such a limit for its due date; then at all, for what is urgent by its priority too
DUE_OVERTIME_LEVEL, OVERTIME_LEVEL = 2, 6
_AT_RISK, _CARRIED_OVER, _THIS_WEEK = 0, 3, 4
# No priority given is neither high nor low
_PRIORITIES = {Priority.URGENT: 0, Priority.HIGH: 1, Priority.MEDIUM: 2, None: 2, Priority.LOW: 3}
# By priority, in that order
_REST = (5, 7, 8, 9)
LEVELS = _REST[-1] + 1
_SLACK_RANKS = 7
_FAR = 1 << 40
_DAY = 24 * 60 // STEP_MINUTES


@dataclass(frozen=True, slots=True)
class Rank:
    level: int
    weight: int
    why: Why
    # The step it must be done by, with the time left for what depends on it
    due: int | None
    # It misses its due date if it isn't done in this period, or has already
    at_risk: bool
    overdue: bool
    # Overdue, urgent, or to start within a day: placed early, even if other blocks have to move
    urgent: bool
    slack: int
    # Urgent by its priority, or at risk, or needed by such work: a limit for urgent work only gives way for it
    may_go_over: bool

    @property
    def can_be_late(self) -> bool:
        """It may still be in time, or not."""
        return self.at_risk and not self.overdue

    @property
    def order(self) -> tuple[int, int, int]:
        """The most important first."""
        return self.level, -self.weight, self.slack


def _due_dates(loads: list[Load]) -> dict[UUID, int | None]:
    """Each one's own, or earlier when what waits for it needs the time."""
    dues = {load.task.id: step_before(load.task.due) if load.task.due else None for load in loads}
    # Each load comes after what it waits for
    for load in reversed(loads):
        due = dues[load.task.id]
        for before in load.after:
            own = dues[before]
            if due is not None:
                dues[before] = due - load.steps if own is None else min(own, due - load.steps)
    return dues


def _can_wait(load: Load, due: int, hi: int) -> bool:
    """Whether there is time enough for it between the period's end and its due date."""
    later = [(step_before(each.starts_at), step_before(each.ends_at)) for each in load.task.allowed]
    later = [(max(start, hi), min(end, due)) for start, end in later if end > hi]
    return (sum(max(0, end - start) for start, end in later) if later else due - hi) >= load.steps


def _own_rank(load: Load, due: int | None, lo: int, hi: int) -> Rank:
    priority = _PRIORITIES[load.task.priority]
    slack = _FAR if due is None else due - lo - load.steps
    overdue = load.task.due is not None and step_before(load.task.due) <= lo
    at_risk = due is not None and not _can_wait(load, due, hi)
    if at_risk:
        level, why = _AT_RISK, Why.OVERDUE if overdue else Why.DUE
    elif load.objective is Objective.CARRIED_OVER:
        level, why = _CARRIED_OVER, Why.CARRIED_OVER
    elif load.objective is Objective.THIS_WEEK:
        level, why = _THIS_WEEK, Why.OBJECTIVE
    else:
        level, why = _REST[priority], Why.PRIORITY
    urgent = overdue or priority == 0 or slack < _DAY
    return Rank(level, 1 << (3 - priority), why, due, at_risk, overdue, urgent, slack, at_risk or priority == 0)


def _slack_rank(slack: int) -> int:
    """7 when it must start today, one less for each day more."""
    days = max(0, slack) // _DAY
    return max(0, _SLACK_RANKS - days)


def ranks_of(loads: list[Load], lo: int, hi: int) -> list[Rank]:
    """One for each load. What more important work waits for matters as much as it."""
    dues = _due_dates(loads)
    ranks = {load.task.id: _own_rank(load, dues[load.task.id], lo, hi) for load in loads}
    for load in reversed(loads):
        mine = ranks[load.task.id]
        for before in load.after:
            theirs = ranks[before] = replace(ranks[before], may_go_over=ranks[before].may_go_over or mine.may_go_over)
            if mine.level < theirs.level:
                ranks[before] = replace(
                    theirs, level=mine.level, weight=mine.weight, why=Why.NEEDED_FIRST, urgent=mine.urgent
                )
    return [
        replace(rank, weight=rank.weight * (_SLACK_RANKS + 1) + _slack_rank(rank.slack))
        for rank in (ranks[load.task.id] for load in loads)
    ]
