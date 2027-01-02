"""
A plan at once: one task after the other, the most important first, each part where it breaks the fewest rules.

It never undoes a choice, so it isn't the best plan; `jess.solver.improve` starts from it. `explain` uses it too, to try
one more task in a plan.
"""

from bisect import bisect_left, insort
from collections import Counter
from collections.abc import Iterator, Sequence
from typing import NamedTuple

from jess.solver.grid import Ranges, meeting, merged
from jess.solver.pauses import Pause, Work, too_long
from jess.solver.problem import Part, Problem, Unit
from jess.solver.score import Starts, broken_alone, broken_gap, joined, shared

_DAY = 288


class Place(NamedTuple):
    late: bool
    cost: int
    moved: bool
    start: int


class _RuledOut(Exception):  # noqa: N818 - not an error: the place is no good
    """A rule that must hold would be broken."""


def _more(costs: Sequence[int | None], before: Sequence[int | None]) -> int:
    """What a block adds to what the rules broken cost."""
    if costs.count(None) > before.count(None):
        raise _RuledOut
    return max(0, sum(each or 0 for each in costs) - sum(each or 0 for each in before))


class Builder:
    """A plan being filled."""

    def __init__(self, problem: Problem, starts: Starts | None = None) -> None:
        self.problem = problem
        self.starts: list[int | None] = [None] * len(problem.parts)
        self._blocks: list[Work] = []
        self._works = list(problem.works)
        # The steps of each unit in each limit
        self._there: list[Counter[int | None]] = [Counter() for _ in problem.limits]
        for part, start in zip(problem.parts, starts or (), strict=False):
            if start is not None:
                self.put(part, start)

    def put(self, part: Part, start: int) -> None:
        block = Work(start, start + part.size, part.unit)
        self.starts[part.index] = start
        for works in (self._blocks, self._works):
            insort(works, block, key=lambda work: (work.start, work.end))
        self._count(block, 1)

    def _count(self, block: Work, times: int) -> None:
        for limit, there in zip(self.problem.limits, self._there, strict=True):
            if block.unit in limit.units:
                there[block.unit] += times * shared(block, limit.span)

    def _take_back(self, part: Part) -> None:
        start = self.starts[part.index]
        if start is not None:
            self.starts[part.index] = None
            block = Work(start, start + part.size, part.unit)
            for works in (self._blocks, self._works):
                works.remove(block)
            self._count(block, -1)

    def earliest(self, unit: Unit) -> int | None:
        """After all it waits for; None when some of that isn't in the plan."""
        found = unit.earliest
        for each in unit.after:
            last = self.problem.parts[self.problem.units[each].parts[-1]]
            start = self.starts[last.index]
            if start is None:
                return None
            found = max(found, start + last.size)
        return found

    def taken(self) -> Ranges:
        """The time of the blocks there are."""
        return merged((block.start, block.end) for block in self._blocks)

    def _free(self, part: Part, earliest: int, among: Ranges | None = None) -> Iterator[int]:
        """The legal starts from the earliest on, clear of the blocks there are."""
        ends = [block.end for block in self._blocks]
        for first, last in part.starts if among is None else meeting(part.starts, among):
            start = max(first, earliest)
            while start < last:
                # The first block that isn't over yet: they don't overlap, so their ends are in order too
                index = bisect_left(ends, start + 1)
                if index < len(ends) and self._blocks[index].start < start + part.size:
                    start = ends[index]
                    continue
                yield start
                start += 1

    def _limits_cost(self, block: Work) -> int:
        cost = 0
        for limit, there in zip(self.problem.limits, self._there, strict=True):
            steps = shared(block, limit.span) if block.unit in limit.units else 0
            if not steps:
                continue
            if limit.tasks:
                before = len(+there)
                after = before + (not there[block.unit])
            else:
                before = there.total() * limit.scale
                after = before + steps * limit.scale
            more = limit.over(after) - limit.over(before)
            if more and (limit.cost is None or block.unit in limit.ordinary):
                raise _RuledOut
            cost += more * (limit.cost or 0)
        return cost

    def _gaps_cost(self, block: Work) -> int:
        cost = 0
        for gap in self.problem.gaps:
            first, last = block.start - gap.steps, block.end + gap.steps
            near = [other for other in self._blocks if other.end > first and other.start < last]
            if near or block.unit in gap.units:
                costs = [each.cost for each in broken_gap(gap, self.problem.taken, sorted([*near, block]))]
                if costs:
                    cost += _more(costs, [each.cost for each in broken_gap(gap, self.problem.taken, near)])
        return cost

    def _lengths_cost(self, block: Work) -> int:
        if not self.problem.lengths:
            return 0
        whole = next(each for each in joined(sorted([*self._blocks, block])) if each.end >= block.end)
        cost = 0
        for length in self.problem.lengths:
            if block.unit in length.units and whole.end - whole.start > length.steps:
                if length.cost is None:
                    raise _RuledOut
                cost += length.cost
        return cost

    def _pauses_cost(self, block: Work) -> int:
        cost = 0
        for pause in self.problem.pauses:
            around = _around(pause, self._works, block)
            place = _index(around, block)
            costs = [pause.cost_of(each.units) for each in too_long(pause, [*around[:place], block, *around[place:]])]
            if costs:
                cost += _more(costs, [pause.cost_of(each.units) for each in too_long(pause, around)])
        return cost

    def _keep_trips(self, block: Work) -> None:
        travel = self.problem.travel
        if not travel:
            return
        place = _index(self._blocks, block)
        before = self._blocks[place - 1] if place else None
        after = self._blocks[place] if place < len(self._blocks) else None
        for one, other in ((before, block), (block, after)):
            if not travel.fits(one, other, self.problem.taken, self.problem.lo):
                raise _RuledOut

    def _look(self, part: Part, start: int, *, keeping: bool) -> Place:
        """The place by the rules on the block alone: it may cost more, never less."""
        cost = sum(each.cost or 0 for each in broken_alone(part, start))
        moved = keeping and part.current is not None and start != part.current
        return Place(self.problem.is_late(part, start), cost, moved, start)

    def _place(self, part: Part, look: Place) -> Place | None:
        """With the rules on several blocks; None when one that must hold rules it out."""
        block = Work(look.start, look.start + part.size, part.unit)
        try:
            self._keep_trips(block)
            cost = self._limits_cost(block) + self._gaps_cost(block) + self._lengths_cost(block)
            cost += self._pauses_cost(block)
        except _RuledOut:
            return None
        return look._replace(cost=look.cost + cost)

    def best(self, part: Part, earliest: int, among: Ranges | None = None) -> Place | None:
        """Its best place, `among` these starts when given."""
        keeping = not self.problem.units[part.unit].rank.urgent
        best: Place | None = None
        for look in sorted(self._look(part, start, keeping=keeping) for start in self._free(part, earliest, among)):
            if best is not None and best <= look:
                break
            place = self._place(part, look)
            if place is not None and (best is None or place < best):
                best = place
        return best

    def fill(self, unit: Unit) -> bool:
        """Place its parts, as many as there is time for. True when all of them are."""
        earliest = self.earliest(unit)
        for index in unit.parts:
            part = self.problem.parts[index]
            if (start := self.starts[index]) is None:
                place = None if earliest is None else self.best(part, earliest)
                if place is None:
                    return False
                start = place.start
                self.put(part, start)
            earliest = max(earliest or 0, start + part.size)
        return True

    def keep(self, unit: Unit) -> None:
        """Leave it all where the current plan has it, if that breaks no rule."""
        earliest = self.earliest(unit)
        for index in unit.parts:
            part = self.problem.parts[index]
            start = part.current
            place = None
            if start is not None and earliest is not None and start >= earliest and start in self._free(part, start):
                place = self._place(part, self._look(part, start, keeping=True))
            if place is None or place[:3] != (False, 0, False):
                for each in unit.parts:
                    self._take_back(self.problem.parts[each])
                return
            self.put(part, place.start)
            earliest = place.start + part.size


def _index(works: Sequence[Work], block: Work) -> int:
    return bisect_left(works, (block.start, block.end), key=lambda work: (work.start, work.end))


def _around(pause: Pause, works: Sequence[Work], block: Work) -> list[Work]:
    """The works that may be in one stretch with the block: a gap longer than any break asked ends it."""
    enough = pause.break_after(_DAY)
    place = _index(works, block)
    first, start = place, block.start
    while first and start - works[first - 1].end < enough:
        first -= 1
        start = min(start, works[first].start)
    last, end = place, block.end
    while last < len(works) and works[last].start - end < enough:
        end = max(end, works[last].end)
        last += 1
    return list(works[first:last])


def in_order(problem: Problem) -> list[Unit]:
    """The most important first, each after what it waits for."""
    waiting = sorted(problem.units, key=lambda unit: (unit.rank.order, unit.index))
    settled: set[int] = set()
    found: list[Unit] = []
    while waiting:
        unit = next(each for each in waiting if settled.issuperset(each.after))
        waiting.remove(unit)
        settled.add(unit.index)
        found.append(unit)
    return found


def first_plan(problem: Problem, *, keeping: bool) -> Starts:
    """From nothing, or around the current plan's blocks."""
    builder = Builder(problem)
    order = in_order(problem)
    if keeping:
        for unit in order:
            if not unit.rank.urgent:
                builder.keep(unit)
    for unit in order:
        builder.fill(unit)
    return tuple(builder.starts)
