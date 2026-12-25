"""A part of the week to plan again: the blocks of some days and some tasks that have no place, around all the others."""

from collections.abc import Iterable, Sequence
from dataclasses import replace
from itertools import combinations, pairwise

from jess.solver.first_plan import in_order
from jess.solver.grid import STEP_MINUTES, Range, Ranges, meeting, merged, starts_in, without
from jess.solver.pauses import Work
from jess.solver.problem import Part, Problem, Unit
from jess.solver.score import Starts, blocks_of, joined, used

_HOUR = 60 // STEP_MINUTES
_DAY = 24 * _HOUR
# Tasks with no place tried at once: the most important, and others in turn
_FIRST, _IN_TURN = 3, 3


def _good_ranges(part: Part) -> list[Range]:
    """When it would be, soft rules kept."""
    starts = part.starts
    for rule in part.soft:
        starts = meeting(starts, rule.starts) or starts
    return [(first, last - 1 + part.size) for first, last in starts]


def days_of(problem: Problem) -> list[Range]:
    """The period cut about once a day, in the middle of the quietest time."""
    ranges = [each for part in problem.parts for each in _good_ranges(part)]
    ranges += [(work.start, work.end) for work in problem.works]
    cuts = [problem.lo]
    while cuts[-1] + _DAY * 5 // 4 < problem.hi:
        first = cuts[-1] + (_DAY * 3 // 4 if len(cuts) > 1 else _HOUR)
        hours = range(first, cuts[-1] + _DAY * 5 // 4, _HOUR)
        busy = {hour: sum(start < hour < end for start, end in ranges) for hour in hours}
        quiet = [hour for hour in hours if busy[hour] == min(busy.values())]
        cuts.append(quiet[len(quiet) // 2])
    cuts.append(problem.hi)
    return [each for each in pairwise(cuts) if any(meeting(p.starts, (each,)) for p in problem.parts)]


def windows(days: Sequence[Range]) -> list[tuple[Range, ...]]:
    """Each day, then two at a time, the nearest to each other first."""
    pairs = sorted(combinations(range(len(days)), 2), key=lambda pair: (pair[1] - pair[0], pair[0]))
    return [(day,) for day in days] + [tuple(days[each] for each in pair) for pair in pairs]


def _movable(problem: Problem, plan: Starts, window: Ranges, unit: Unit) -> list[int]:
    """Its last parts, from the first that is in the window, or has no place, and has only such parts after it."""
    found: list[int] = []
    for index in reversed(unit.parts):
        start, size = plan[index], problem.parts[index].size
        if start is not None and not any(first <= start and start + size <= last for first, last in window):
            break
        found.insert(0, index)
    return found


class Neighbourhood:
    """`problem` has the parts to plan again only, `indexes` where each is in the week."""

    def __init__(self, week: Problem, plan: Starts, window: Ranges, turn: int) -> None:
        self._week, self._plan, self._window = week, plan, window
        chosen = self._chosen(turn)
        self.indexes = [index for unit in week.units for index in chosen.get(unit.index, ())]
        moving = set(self.indexes)
        stays = blocks_of(week, tuple(None if i in moving else start for i, start in enumerate(plan)))
        taken = merged([*week.taken, *((block.start, block.end) for block in stays)])
        own = {(block.unit, block.end): block[:2] for block in joined(stays)}
        units = tuple(self._unit(unit, chosen, own) for unit in week.units)
        closed = {
            unit.index: merged([*taken, *self._gaps_after(stays, unit.index)])
            for unit in week.units
            if unit.index in chosen
        }
        parts = [self._part(new, week.parts[old], closed[week.parts[old].unit]) for new, old in enumerate(self.indexes)]
        for unit in units:
            if unit.before and unit.parts:
                parts[unit.parts[0]] = self._touching(parts[unit.parts[0]], unit.before[1], taken)
        self.problem = replace(
            week,
            parts=tuple(parts),
            units=units,
            taken=taken,
            works=tuple(Work(*each, None) for each in merged(w[:2] for w in (*week.works, *stays))),
            limits=tuple(replace(e, room=max(0, e.room - used(e, stays))) for e in week.limits),
        )

    def _chosen(self, turn: int) -> dict[int, list[int]]:
        week, plan = self._week, self._plan
        movable = {unit.index: _movable(week, plan, self._window, unit) for unit in week.units}
        waiting = [unit.index for unit in in_order(week) if any(plan[each] is None for each in movable[unit.index])]
        waiting = [each for each in waiting if self._may_start(movable[each])]
        others = waiting[_FIRST:]
        shift = turn * _IN_TURN % len(others) if others else 0
        tried = {*waiting[:_FIRST], *(others[shift:] + others[:shift])[:_IN_TURN]}
        chosen = {
            index: parts
            for index, parts in movable.items()
            if parts and (index in tried or all(plan[each] is not None for each in parts))
        }
        return self._closed(chosen)

    def _may_start(self, parts: Iterable[int]) -> bool:
        return any(self._plan[each] is None and meeting(self._week.parts[each].starts, self._window) for each in parts)

    def _closed(self, chosen: dict[int, list[int]]) -> dict[int, list[int]]:
        """Without what the blocks that stay depend on, and what depends on a task that has no place."""
        units, plan = self._week.units, self._plan
        while True:
            held = {each for unit in units if unit.index not in chosen and self._has_place(unit) for each in unit.after}
            lost = {unit.index for unit in units if unit.index not in chosen and plan[unit.parts[-1]] is None}
            kept = {i: parts for i, parts in chosen.items() if i not in held and lost.isdisjoint(units[i].after)}
            if len(kept) == len(chosen):
                return kept
            chosen = kept

    def _has_place(self, unit: Unit) -> bool:
        return self._plan[unit.parts[0]] is not None

    def _gaps_after(self, stays: Sequence[Work], unit: int) -> list[Range]:
        """The free time the unit must keep after the blocks that stay."""
        gaps = [(gap, gap.units - gap.exempt) for gap in self._week.gaps if gap.cost is None and unit not in gap.exempt]
        return [(each.end, each.end + gap.steps) for gap, units in gaps for each in stays if each.unit in units]

    def _part(self, index: int, part: Part, closed: Ranges) -> Part:
        clear = starts_in(without(((self._week.lo, self._week.hi),), closed), part.size)
        window = starts_in(self._window, part.size)
        return replace(part, index=index, starts=meeting(meeting(part.starts, clear), window))

    def _touching(self, part: Part, end: int, taken: Ranges) -> Part:
        """It may also follow at once on its own part that stays, whatever gap is asked after that."""
        free = starts_in(meeting(without(((self._week.lo, self._week.hi),), taken), self._window), part.size)
        there = meeting(meeting(self._week.parts[self.indexes[part.index]].starts, free), ((end, end + 1),))
        return replace(part, starts=merged([*part.starts, *there]))

    def _unit(self, unit: Unit, chosen: dict[int, list[int]], blocks: dict[tuple[int | None, int], Range]) -> Unit:
        """After what stays: its own first parts, and what it waits for."""
        parts, week, earliest = chosen.get(unit.index, []), self._week, unit.earliest
        stays = [each for before in unit.after if before not in chosen for each in week.units[before].parts]
        own = [each for each in unit.parts if each not in parts]
        ends = {
            each: start + week.parts[each].size for each in (*stays, *own) if (start := self._plan[each]) is not None
        }
        earliest = max([earliest, *ends.values()])
        before = blocks[unit.index, ends[own[-1]]] if parts and own else None
        after = tuple(each for each in unit.after if each in chosen)
        mine = tuple(self.indexes.index(each) for each in parts)
        return replace(unit, parts=mine, after=after, earliest=earliest, before=before)

    def put_back(self, starts: Sequence[int | None]) -> Starts:
        """The week's plan with these starts for the parts planned again."""
        plan = list(self._plan)
        for index, start in zip(self.indexes, starts, strict=True):
            plan[index] = start
        return tuple(plan)

    def current(self) -> list[int | None]:
        return [self._plan[each] for each in self.indexes]
