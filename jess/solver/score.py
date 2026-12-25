"""How good a plan is, and which rules it breaks: what CP-SAT's plans are judged by, and the first plan is built with."""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import NamedTuple
from uuid import UUID

from jess.solver.grid import Range
from jess.solver.importance import LATE_LEVEL, LEVELS
from jess.solver.limits import LimitSpan
from jess.solver.pauses import Work, too_long
from jess.solver.problem import Part, Problem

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

    # What isn't placed, level by level
    missing: tuple[int, ...]
    broken: int
    # How long the urgent work waits
    waiting: int
    moved: int
    lateness: int


def shared(work: Work, span: Range) -> int:
    """The steps of the work in the span."""
    return max(0, min(work.end, span[1]) - max(work.start, span[0]))


def used(limit: LimitSpan, blocks: Sequence[Work]) -> int:
    """How much of the limit the planned blocks take."""
    touching = [(work, shared(work, limit.span)) for work in blocks if work.unit in limit.units]
    if limit.tasks:
        return len({work.unit for work, steps in touching if steps})
    return sum(steps for _, steps in touching) * limit.scale


def _broken_limits(problem: Problem, blocks: Sequence[Work]) -> Iterator[Broken]:
    for limit in problem.limits:
        if over := limit.over(used(limit, blocks)):
            units = [w.unit for w in blocks if w.unit in limit.units and shared(w, limit.span)]
            cost = None if limit.cost is None else limit.cost * over
            yield Broken(limit.rule_id, cost, *limit.span, tuple(sorted({each for each in units if each is not None})))


def next_start(taken: Sequence[Range], blocks: Sequence[Work], block: Work) -> int | None:
    """When something starts after the block."""
    after = [start for start, _ in taken if start >= block.end]
    after += [other.start for other in blocks if other.start >= block.end]
    return min(after, default=None)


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


def _broken_gaps(problem: Problem, blocks: Sequence[Work]) -> Iterator[Broken]:
    whole = joined(blocks) if problem.gaps else []
    for gap in problem.gaps:
        for block in whole:
            if block.unit in gap.units and block.unit is not None:
                following = next_start(problem.taken, whole, block)
                if following is not None and following - block.end < gap.steps:
                    yield Broken(gap.rule_id, gap.cost, block.end, block.end + gap.steps, (block.unit,))


def broken_together(problem: Problem, blocks: Sequence[Work], works: Sequence[Work]) -> Iterator[Broken]:
    """The rules that depend on several blocks. `works` is all the work there is, in order."""
    yield from _broken_limits(problem, blocks)
    yield from _broken_gaps(problem, blocks)
    yield from _broken_lengths(problem, blocks)
    for pause in problem.pauses:
        for stretch in too_long(pause, works):
            units = tuple(sorted(set(stretch.units)))
            yield Broken(pause.rule_id, pause.cost, stretch.start, stretch.end, units)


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
    broken = broken_rules(problem, starts)
    refused = sum(each.cost is None for each in broken)
    cost = sum(each.cost or 0 for each in broken)
    return Score(refused, tuple(missing), cost, waiting, moved, lateness)
