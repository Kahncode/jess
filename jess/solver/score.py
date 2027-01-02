"""How good a plan is, and which rules it breaks: what CP-SAT's plans are judged by, and the first plan is built with."""

from bisect import bisect_left
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import NamedTuple
from uuid import UUID

from jess.solver.grid import Range, Ranges
from jess.solver.importance import DUE_OVERTIME_LEVEL, LATE_LEVEL, LEVELS, OVERTIME_LEVEL
from jess.solver.limits import LimitSpan, TaskGap
from jess.solver.pauses import Work, too_long
from jess.solver.problem import Part, Problem
from jess.solver.rules import ALLOWED_COST

# What a trip with no time for it is told as: it is no rule of yours, and must hold
_NO_RULE = UUID(int=0)

# Where each part starts, by its index; None when it isn't placed
type Starts = tuple[int | None, ...]


class Broken(NamedTuple):
    rule_id: UUID
    # None: it must hold
    cost: int | None
    start: int
    end: int
    units: tuple[int, ...]


@dataclass(frozen=True, order=True, slots=True)
class Score:
    """In order of importance, each lower is better."""

    # Rules that must hold and don't: no plan to give
    refused: int

    # What isn't placed, level by level, and between two of them how far over the limits for urgent work only
    missing: tuple[int, ...]
    broken: int
    # How long the urgent work waits
    waiting: int
    moved: int
    lateness: int


def shared(work: Work, span: Range) -> int:
    """The steps of the work in the span."""
    return max(0, min(work.end, span[1]) - max(work.start, span[0]))


def used(limit: LimitSpan, blocks: Sequence[Work], among: frozenset[int] | None = None) -> int:
    """How much of the limit the planned blocks take, or those `among` its units."""
    units = limit.units if among is None else among
    touching = [(work, shared(work, limit.span)) for work in blocks if work.unit in units]
    if limit.tasks:
        return len({work.unit for work, steps in touching if steps})
    return sum(steps for _, steps in touching) * limit.scale


def broken_limits(problem: Problem, blocks: Sequence[Work]) -> Iterator[Broken]:
    for limit in problem.limits:
        if over := limit.over(used(limit, blocks)):
            units = [w.unit for w in blocks if w.unit in limit.units and shared(w, limit.span)]
            cost = None if limit.cost is None else limit.cost * over
            yield Broken(limit.rule_id, cost, *limit.span, tuple(sorted({each for each in units if each is not None})))


def _overtime(problem: Problem, blocks: Sequence[Work]) -> tuple[int, int]:
    """How far over the limits for urgent work only: for a due date, and in all."""
    for_due = total = 0
    for limit in problem.limits:
        if limit.urgent is not None and (over := limit.over(taken := used(limit, blocks))):
            for_due += limit.over_for_due(taken, used(limit, blocks, limit.urgent))
            total += over
    return for_due, total


def runs(blocks: Sequence[Work]) -> list[list[Work]]:
    """The parts of a task that touch, together: they are one block in the plan. `blocks` are in order."""
    found: list[list[Work]] = []
    for block in blocks:
        if found and found[-1][-1].unit == block.unit and found[-1][-1].end == block.start:
            found[-1].append(block)
        else:
            found.append([block])
    return found


def joined(blocks: Sequence[Work]) -> list[Work]:
    return [Work(run[0].start, run[-1].end, run[0].unit) for run in runs(blocks)]


def _broken_lengths(problem: Problem, blocks: Sequence[Work]) -> Iterator[Broken]:
    for run in runs(blocks) if problem.lengths else ():
        start, end, unit = run[0].start, run[-1].end, run[0].unit
        for length in problem.lengths:
            over = sum(part.end - start > length.steps for part in run)
            if over and unit is not None and unit in length.units:
                yield Broken(length.rule_id, None if length.cost is None else length.cost * over, start, end, (unit,))


def broken_gap(gap: TaskGap, taken: Ranges, blocks: Sequence[Work]) -> Iterator[Broken]:
    """Each block with something in the free time asked after it. `blocks` are in order."""
    whole = joined(blocks)
    for index, block in enumerate(whole):
        if block.unit is None or block.unit not in gap.units:
            continue
        until = block.end + gap.steps
        after = [other.unit for other in whole[index + 1 :] if other.start < until]
        next_taken = bisect_left(taken, (block.end, block.end))
        fixed = next_taken < len(taken) and taken[next_taken][0] < until
        if not after and not fixed:
            continue
        exempt = {each for each in after if each is not None and each in gap.exempt}
        cost = gap.cost
        if cost is None and (block.unit in gap.exempt or (not fixed and all(each in exempt for each in after))):
            cost = ALLOWED_COST
        yield Broken(gap.rule_id, cost, block.end, until, tuple(sorted({block.unit, *exempt})))


def _broken_trips(problem: Problem, blocks: Sequence[Work]) -> Iterator[Broken]:
    """`blocks` are in order."""
    if not problem.travel:
        return
    for one, other in pairwise([None, *blocks, None]):
        if not problem.travel.fits(one, other, problem.taken, problem.lo):
            units = tuple(each.unit for each in (one, other) if each and each.unit is not None)
            start, end = one.end if one else problem.lo, other.start if other else problem.hi
            yield Broken(_NO_RULE, None, start, end, units)


def broken_together(problem: Problem, blocks: Sequence[Work], works: Sequence[Work]) -> Iterator[Broken]:
    """The rules that depend on several blocks. `works` is all the work there is, in order."""
    yield from broken_limits(problem, blocks)
    for gap in problem.gaps:
        yield from broken_gap(gap, problem.taken, blocks)
    yield from _broken_lengths(problem, blocks)
    yield from _broken_trips(problem, blocks)
    for pause in problem.pauses:
        for stretch in too_long(pause, works):
            units = tuple(sorted(set(stretch.units)))
            yield Broken(pause.rule_id, pause.cost_of(units), stretch.start, stretch.end, units)


def broken_alone(part: Part, start: int) -> Iterator[Broken]:
    for rule in part.soft:
        if not any(first <= start < last for first, last in rule.starts):
            yield Broken(rule.rule_id, rule.cost, start, start + part.size, (part.unit,))


def blocks_of(problem: Problem, starts: Starts) -> list[Work]:
    placed = [(part, start) for part, start in zip(problem.parts, starts, strict=True) if start is not None]
    return sorted(Work(start, start + part.size, part.unit) for part, start in placed)


def works_with(problem: Problem, blocks: Sequence[Work]) -> list[Work]:
    """All the work there is, in order: what was there already and the planned blocks."""
    return sorted([*problem.works, *blocks], key=lambda work: (work.start, work.end))


def broken_rules(problem: Problem, starts: Starts) -> list[Broken]:
    blocks = blocks_of(problem, starts)
    found = list(broken_together(problem, blocks, works_with(problem, blocks)))
    for part, start in zip(problem.parts, starts, strict=True):
        if start is not None:
            found += broken_alone(part, start)
    return found


def early_weight(problem: Problem, part: Part) -> int:
    """How much sooner matters for it, among the others: more for what matters more."""
    rank = problem.units[part.unit].rank
    return 1 + 2 * (LEVELS - rank.level)


def score(problem: Problem, starts: Starts) -> Score:
    missing = [0] * LEVELS
    waiting = moved = lateness = 0
    for part, start in zip(problem.parts, starts, strict=True):
        rank = problem.units[part.unit].rank
        if start is None:
            missing[rank.level] += part.worth
            missing[LATE_LEVEL] += part.worth if rank.can_be_late else 0
            moved += part.current is not None
            continue
        if problem.is_late(part, start):
            missing[rank.level] += part.worth
        moved += part.current is not None and part.current != start
        early = (start - problem.lo) * early_weight(problem, part)
        waiting += early if rank.urgent else 0
        lateness += early
    missing[DUE_OVERTIME_LEVEL], missing[OVERTIME_LEVEL] = _overtime(problem, blocks_of(problem, starts))
    broken = broken_rules(problem, starts)
    refused = sum(each.cost is None for each in broken)
    cost = sum(each.cost or 0 for each in broken)
    return Score(refused, tuple(missing), cost, waiting, moved, lateness)
