"""Where one block may start by the rules that look at it alone, and the soft rules it may break."""

from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID

from jess.solver.grid import STEP_MINUTES, Range, Ranges, meeting, merged, starts_in, step_after, step_before, steps_for
from jess.solver.rules import ALLOWED_COST, applying, pinned_before_gap
from jess.solver.types import Gap, LongestTask, Outside, Span, Spans, Task, Week, Within


@dataclass(frozen=True, slots=True)
class SoftRule:
    rule_id: UUID
    cost: int
    # The starts that keep it
    starts: Ranges


def inside(spans: Spans) -> Ranges:
    """The whole steps inside the spans."""
    return merged((step_after(each.starts_at), step_before(each.ends_at)) for each in spans)


def _touched(spans: Spans) -> Ranges:
    return merged((step_before(each.starts_at), step_after(each.ends_at)) for each in spans)


def _around(period: Range, closed: Ranges) -> Ranges:
    """The period without what is closed."""
    lo, hi = period
    edges = [lo, *(min(hi, max(lo, edge)) for each in closed for edge in each), hi]
    return tuple((start, end) for start, end in zip(edges[::2], edges[1::2], strict=True) if start < end)


def _just_after(there: Iterable[Span], minutes: int) -> Ranges:
    ends = [step_after(each.ends_at) for each in there]
    return merged((end, end + steps_for(minutes)) for end in ends)


def kept_by(week: Week, rule: Within | Outside | Gap | LongestTask, size: int, period: Range) -> Ranges:
    """The starts of a block of this size that keep the rule."""
    match rule:
        case Within():
            return starts_in(meeting(inside(rule.spans), (period,)), size)
        case Outside():
            return starts_in(_around(period, _touched(rule.spans)), size)
        case Gap():
            # After the planned blocks of its tasks, it is about the plan: `jess.solver.limits`
            meetings = [each for each in week.busy if each.is_meeting]
            before = meetings if rule.tasks is None else pinned_before_gap(week, rule)
            return starts_in(_around(period, _just_after(before, rule.minutes)), size)
        case LongestTask():
            return starts_in((period,), size) if size * STEP_MINUTES <= rule.minutes else ()


def free_starts(task: Task, size: int, period: Range, taken: Ranges) -> Ranges:
    """Where it is allowed and nothing is in the way."""
    if period[0] >= period[1]:
        return ()
    return starts_in(meeting(meeting(inside(task.allowed), (period,)), _around(period, taken)), size)


def legal_starts(
    week: Week, task: Task, size: int, period: Range, taken: Ranges
) -> tuple[Ranges, tuple[SoftRule, ...]]:
    starts = free_starts(task, size, period, taken)
    soft: list[SoftRule] = []
    for rule, cost in applying(week, task.id, Within, Outside, Gap, LongestTask):
        kept = kept_by(week, rule, size, period)
        if cost is None:
            starts = meeting(starts, kept)
        elif not isinstance(rule, LongestTask):
            # How long a task is in one go depends on its other parts too: `jess.solver.limits`
            soft.append(SoftRule(rule.id, cost, kept))
    for rule in week.rules:
        if isinstance(rule, Gap) and (exempt := pinned_before_gap(week, rule, exempt=True)):
            kept = starts_in(_around(period, _just_after(exempt, rule.minutes)), size)
            soft.append(SoftRule(rule.id, ALLOWED_COST, kept))
    return starts, tuple(soft)
