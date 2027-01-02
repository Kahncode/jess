"""The rules on how much there may be in a day, an evening or a week, and on the length of each task and the gap after."""

from dataclasses import dataclass, replace
from fractions import Fraction
from uuid import UUID

from jess.solver.grid import STEP_MINUTES, Range, overlap, step_after, step_before, steps_for
from jess.solver.importance import LATE_LEVEL, Rank
from jess.solver.rules import ALLOWED_COST, SOFT_COST, counted, covered, exempted, in_scope
from jess.solver.types import Gap, Limit, LongestTask, Strength, Week
from jess.solver.work import Load


@dataclass(frozen=True, slots=True)
class LimitSpan:
    """One span of a limit: at most `room` for the units it counts, in `scale` for each step, or one for each task."""

    rule_id: UUID
    # None: it must hold. Otherwise the cost of each step, or task, too many
    cost: int | None
    # Less, in tasks, those a pinned block already counts
    units: frozenset[int]
    span: Range
    # In tasks rather than in time
    tasks: bool
    room: int
    scale: int
    # What one step, or one task, too many is in the same measure
    one: int
    # By how much what is there already is over it
    beyond: int = 0
    # Of a limit that gives way only for urgent work: the units it never gives way for, and those it does by their
    # priority alone. It does for all the others by their due date
    ordinary: frozenset[int] = frozenset()
    urgent: frozenset[int] | None = None

    def over(self, used: int) -> int:
        """The steps, or tasks, too many."""
        return max(0, -(-(used - self.room) // self.one))

    def over_for_due(self, used: int, urgent: int) -> int:
        """Of those, the ones that only a due date is the reason for: not for the `urgent` among what is used."""
        return max(0, self.over(used) - urgent // self.one)


@dataclass(frozen=True, slots=True)
class TaskGap:
    """Free time after each block of these units. Parts that touch are one block."""

    rule_id: UUID
    # None: it must hold, but between two blocks when one is of an exempt unit
    cost: int | None
    units: frozenset[int]
    exempt: frozenset[int]
    steps: int


@dataclass(frozen=True, slots=True)
class TaskLength:
    """The most of one of these units in one go, parts that touch together."""

    rule_id: UUID
    # None: it must hold. Otherwise the cost of each part that goes beyond
    cost: int | None
    units: frozenset[int]
    steps: int


def task_lengths(week: Week, loads: list[Load]) -> tuple[TaskLength, ...]:
    ids = [load.task.id for load in loads]
    found = []
    for rule in week.rules:
        if isinstance(rule, LongestTask):
            steps, units = rule.minutes // STEP_MINUTES, counted(week, rule, ids)
            found.append(TaskLength(rule.id, _cost(rule), units, steps))
            exempt = covered(rule, ids) - units
            if exempt:
                found.append(TaskLength(rule.id, ALLOWED_COST, exempt, steps))
    return tuple(found)


def task_gaps(week: Week, loads: list[Load]) -> tuple[TaskGap, ...]:
    """The gaps of rules on tasks; those after meetings and pinned blocks are in `jess.solver.placing`."""
    ids = [load.task.id for load in loads]
    return tuple(
        TaskGap(rule.id, _cost(rule), covered(rule, ids), exempted(week, rule, ids), steps_for(rule.minutes))
        for rule in week.rules
        if isinstance(rule, Gap) and rule.tasks is not None
    )


def _cost(rule: Gap | Limit | LongestTask) -> int | None:
    return SOFT_COST if rule.strength is Strength.WHEN_POSSIBLE else None


def _pinned_tasks(week: Week, rule: Limit, span: Range) -> set[UUID]:
    """The tasks of the limit with a pinned block in the span."""
    pinned = [each for each in week.pinned if in_scope(rule, each.task_id)]
    return {p.task_id for p in pinned if overlap(step_before(p.starts_at), step_after(p.ends_at), [span])}


def _there_already(week: Week, rule: Limit, span: Range) -> int:
    """The steps of the limit that meetings and pinned blocks take."""
    pinned = [each for each in week.pinned if in_scope(rule, each.task_id)]
    meetings = [each for each in week.busy if each.is_meeting] if rule.counts_meetings else []
    # Two meetings at once are counted once
    end = total = 0
    for start, last in sorted((step_before(e.starts_at), step_after(e.ends_at)) for e in (*meetings, *pinned)):
        total += overlap(max(start, end), max(last, end), [span])
        end = max(end, last)
    return total


def limit_spans(week: Week, loads: list[Load], ranks: list[Rank], break_share: Fraction) -> tuple[LimitSpan, ...]:
    ids = [load.task.id for load in loads]
    found = []
    for rule in week.rules:
        if isinstance(rule, Limit):
            share = break_share if rule.counts_meetings else Fraction(0)
            spans = [(step_before(each.starts_at), step_after(each.ends_at)) for each in rule.spans]
            found += [_for_urgent(rule, _limit_span(week, rule, ids, span, 1 + share), ranks) for span in spans]
    return tuple(found)


def _limit_span(week: Week, rule: Limit, ids: list[UUID], span: Range, each_step: Fraction) -> LimitSpan:
    units, cost = counted(week, rule, ids), _cost(rule)
    if rule.max_tasks is not None:
        pinned = _pinned_tasks(week, rule, span)
        units -= {index for index, each in enumerate(ids) if each in pinned}
        left, scale, one = rule.max_tasks - len(pinned), 1, 1
    else:
        scale, one = each_step.numerator, each_step.denominator
        left = (rule.minutes or 0) // STEP_MINUTES * one - _there_already(week, rule, span) * scale
        cost = None if cost is None else 1
    tasks = rule.max_tasks is not None
    return LimitSpan(
        rule.id, cost, units, span, tasks=tasks, room=max(0, left), scale=scale, one=one, beyond=max(0, -left)
    )


def _for_urgent(rule: Limit, limit: LimitSpan, ranks: list[Rank]) -> LimitSpan:
    if limit.cost is None or not rule.only_for_urgent:
        return limit
    ordinary = frozenset(each for each in limit.units if not ranks[each].may_go_over)
    urgent = frozenset(each for each in limit.units - ordinary if ranks[each].level > LATE_LEVEL)
    return replace(limit, ordinary=ordinary, urgent=urgent)
