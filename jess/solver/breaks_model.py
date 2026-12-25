"""
The rules on breaks in the model: work is put in stretches, in order, with a real break between two.

A stretch is within one of the days given (`jess.solver.neighbourhoods`), so a part only chooses among those of a day.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise

from jess.solver.grid import STEP_MINUTES, Range, meeting, merged
from jess.solver.model import Expression, WeekModel
from jess.solver.pauses import Pause, Work, stretches
from jess.solver.problem import Part, Problem
from jess.solver.rules import ALLOWED_COST

# Work so close to a day may be in a stretch of it
_NEAR = 120 // STEP_MINUTES
# A day holds more stretches than this only when meetings make them
_MOST_STRETCHES = 6


@dataclass(slots=True)
class _Stretch:
    start: Expression
    end: Expression
    # The steps of work in it, and how many blocks
    worked: Expression
    count: Expression
    inside: list[tuple[Part, Expression]]


def _fixed(problem: Problem) -> list[Work]:
    """What isn't moved, that with no real break in between as one. `unit` is unused."""
    works = list(problem.works)
    for pause in problem.pauses:
        works = [Work(each.start, each.end, None) for each in stretches(pause, works)]
    return works


class BreaksModel:
    def __init__(self, model: WeekModel, days: Sequence[Range]) -> None:
        self._model, self._problem, self._cp = model, model.problem, model.cp
        if not self._problem.pauses:
            return
        fixed = _fixed(self._problem)
        edges = [edge for each in (*days, *fixed) for edge in each[:2]]
        self._span = min(edges), max(edges)
        self._stretches: list[_Stretch] = []
        self._chosen: list[list[Expression]] = [[] for _ in self._problem.parts]
        for day in days:
            here = [work for work in fixed if work.end > day[0] - _NEAR and work.start < day[1] + _NEAR]
            self._add_day(day, here)
            fixed = [work for work in fixed if work not in here]
        for part, chosen in zip(self._problem.parts, self._chosen, strict=True):
            self._cp.add(sum(chosen) == model.placed[part.index])
        for before, after in pairwise(self._stretches):
            self._cp.add(after.start >= before.end)
        for pause in self._problem.pauses:
            self._keep(pause)

    def _count(self, day: Range, parts: list[Part], fixed: int) -> int:
        """Enough stretches for the work that can be in the day."""
        longest = min(pause.longest for pause in self._problem.pauses)
        room = merged((first, last - 1 + part.size) for part in parts for first, last in part.starts)
        steps = min(sum(end - start for start, end in meeting(room, (day,))), sum(part.size for part in parts))
        return fixed + min(_MOST_STRETCHES, len(parts), 1 + -(-steps // longest))

    def _add_day(self, day: Range, fixed: list[Work]) -> None:
        parts = [part for part in self._problem.parts if meeting(part.starts, (day,))]
        found = [self._new_stretch() for _ in range(self._count(day, parts, len(fixed)))]
        for part in parts:
            for stretch in found:
                chosen = self._cp.new_bool_var("")
                self._model.in_ranges(part, (day,), chosen)
                self._cp.add(stretch.start <= self._model.starts[part.index]).only_enforce_if(chosen)
                self._cp.add(stretch.end >= self._model.starts[part.index] + part.size).only_enforce_if(chosen)
                self._chosen[part.index].append(chosen)
                stretch.inside.append((part, chosen))
                stretch.worked += chosen * part.size
                stretch.count += chosen
        for work in fixed:
            literals = []
            for stretch in found:
                chosen = self._cp.new_bool_var("")
                self._cp.add(stretch.start <= work.start).only_enforce_if(chosen)
                self._cp.add(stretch.end >= work.end).only_enforce_if(chosen)
                literals.append(chosen)
                stretch.worked += chosen * (work.end - work.start)
                stretch.count += chosen
            self._cp.add_exactly_one(literals)
        self._stretches += found

    def _new_stretch(self) -> _Stretch:
        start, end = (self._cp.new_int_var(*self._span, "") for _ in range(2))
        self._cp.add(start <= end)
        return _Stretch(start, end, 0, 0, [])

    def _keep(self, pause: Pause) -> None:
        long = any(part.size > pause.longest for part in self._problem.parts)
        bound = [
            self._model.any_of([chosen for part, chosen in each.inside if part.unit in pause.units])
            for each in self._stretches
        ]
        for index, (stretch, planned) in enumerate(zip(self._stretches, bound, strict=True)):
            kept = []
            exempt = [chosen for part, chosen in stretch.inside if part.unit in pause.exempt]
            if pause.cost is not None or exempt:
                broken = self._cp.new_bool_var("")
                self._model.cost(broken, ALLOWED_COST if pause.cost is None else pause.cost)
                kept.append(~broken)
                if pause.cost is None:
                    self._cp.add_bool_or(~broken, *exempt)
            if pause.long_blocks and long:
                alone = self._cp.new_bool_var("")
                self._cp.add(stretch.count <= 1).only_enforce_if(alone)
                short = [~alone]
            else:
                short = []
            self._cp.add(stretch.end - stretch.start <= pause.longest).only_enforce_if(planned, *kept, *short)
            if index + 1 == len(self._stretches):
                continue
            rest = self._stretches[index + 1].start - stretch.end
            for literal in (planned, bound[index + 1]):
                self._cp.add(rest >= pause.least).only_enforce_if(literal, *kept)
                if pause.per_hour:
                    self._cp.add(rest * 60 >= stretch.worked * pause.per_hour).only_enforce_if(literal, *kept)
