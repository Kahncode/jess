"""The rules on how much there may be in a day, an evening or a week, and on the free time after each task."""

from dataclasses import dataclass
from fractions import Fraction
from uuid import UUID

from jess.solver.grid import STEP_MINUTES, Range, overlap, step_after, step_before, steps_for
from jess.solver.rules import SOFT_COST, counted, in_scope
from jess.solver.types import Gap, Limit, Strength, Week
from jess.solver.work import Load


@dataclass(frozen=True, slots=True)
class LimitSpan:
    """One span of a limit: at most `room` for the units it counts, in `scale` for each step, or one for each task."""

    rule_id: UUID
    # None: it must hold. Otherwise the cost of each step, or task, too many
    cost: int | None
    units: frozenset[int]
    span: Range
    # In tasks rather than in time
    tasks: bool
    room: int
    scale: int
    # What one step, or one task, too many is in the same measure
    one: int

    def over(self, used: int) -> int:
        """The steps, or tasks, too many."""
        return max(0, -(-(used - self.room) // self.one))


@dataclass(frozen=True, slots=True)
class TaskGap:
    """Free time after each block of these units."""

    rule_id: UUID
    cost: int | None
    units: frozenset[int]
    steps: int


def task_gaps(week: Week, loads: list[Load]) -> tuple[TaskGap, ...]:
    """The gaps of rules on tasks; those after meetings are in `jess.solver.placing`."""
    ids = [load.task.id for load in loads]
    return tuple(
        TaskGap(rule.id, _cost(rule), counted(week, rule, ids), steps_for(rule.minutes))
        for rule in week.rules
        if isinstance(rule, Gap) and rule.tasks is not None
    )


def _cost(rule: Gap | Limit) -> int | None:
    return SOFT_COST if rule.strength is Strength.WHEN_POSSIBLE else None


def _there_already(week: Week, rule: Limit, span: Range) -> int:
    """The steps, or tasks, of the limit that meetings and pinned blocks take."""
    pinned = [each for each in week.pinned if in_scope(rule, each.task_id)]
    if rule.max_tasks is not None:
        return len({p.task_id for p in pinned if overlap(step_before(p.starts_at), step_after(p.ends_at), [span])})
    meetings = [each for each in week.busy if each.is_meeting] if rule.counts_meetings else []
    # Two meetings at once are counted once
    end = total = 0
    for start, last in sorted((step_before(e.starts_at), step_after(e.ends_at)) for e in (*meetings, *pinned)):
        total += overlap(max(start, end), max(last, end), [span])
        end = max(end, last)
    return total


def limit_spans(week: Week, loads: list[Load], break_share: Fraction) -> tuple[LimitSpan, ...]:
    ids = [load.task.id for load in loads]
    found = []
    for rule in week.rules:
        if not isinstance(rule, Limit):
            continue
        each_step = 1 + break_share if rule.counts_meetings else Fraction(1)
        for each in rule.spans:
            span = step_before(each.starts_at), step_after(each.ends_at)
            there = _there_already(week, rule, span)
            units = counted(week, rule, ids)
            if rule.max_tasks is not None:
                room = max(0, rule.max_tasks - there)
                found.append(LimitSpan(rule.id, _over_cost(rule), units, span, True, room, 1, 1))  # noqa: FBT003
            else:
                most = (rule.minutes or 0) // STEP_MINUTES * each_step.denominator
                room = max(0, most - there * each_step.numerator)
                cost = None if _cost(rule) is None else 1
                found.append(
                    LimitSpan(rule.id, cost, units, span, False, room, each_step.numerator, each_step.denominator)  # noqa: FBT003
                )
    return tuple(found)


def _over_cost(rule: Limit) -> int | None:
    return _cost(rule)
