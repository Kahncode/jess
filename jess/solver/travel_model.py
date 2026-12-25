"""The way to a task and back in the model: each block with its trips, or one trip shared with the block after it."""

from collections import defaultdict

from jess.solver.model import Expression, WeekModel
from jess.solver.problem import Part


class TravelModel:
    def __init__(self, model: WeekModel) -> None:
        self._model, self._problem, self._cp = model, model.problem, model.cp
        self._travel = model.problem.travel
        moving = [each for each in self._problem.parts if {each.unit} & {*self._travel.there, *self._travel.back}]
        if not moving:
            return
        most = max((*self._travel.there.values(), *self._travel.back.values()))
        self._span = self._problem.lo, self._problem.hi + most
        self._follows: dict[int, list[Expression]] = defaultdict(list)
        self._followed: dict[int, list[Expression]] = defaultdict(list)
        self._leaves = {each.index: self._cp.new_int_var(*self._span, "") for each in moving}
        self._home = {each.index: self._cp.new_int_var(*self._span, "") for each in moving}
        for one in moving:
            for other in moving:
                if one is not other and (way := self._travel.near.get((one.unit, other.unit))) is not None:
                    self._share(one, other, way)
        for part in moving:
            self._go_alone(part)
        self._keep_clear()

    def _share(self, one: Part, other: Part, way: int) -> None:
        shared = self._cp.new_bool_var("")
        start, end = self._model.starts[other.index], self._model.starts[one.index] + one.size
        for part in (one, other):
            self._cp.add_implication(shared, self._model.placed[part.index])
        self._cp.add(start >= end + way).only_enforce_if(shared)
        # The time between them is the first one's
        self._cp.add(self._home[one.index] == start).only_enforce_if(shared)
        self._cp.add(self._leaves[other.index] == start).only_enforce_if(shared)
        self._followed[one.index].append(shared)
        self._follows[other.index].append(shared)

    def _go_alone(self, part: Part) -> None:
        start, placed = self._model.starts[part.index], self._model.placed[part.index]
        there, back = self._travel.there.get(part.unit, 0), self._travel.back.get(part.unit, 0)
        before, after = self._follows[part.index], self._followed[part.index]
        self._cp.add_at_most_one(before)
        self._cp.add_at_most_one(after)
        alone = [placed, *(~each for each in before)]
        self._cp.add(self._leaves[part.index] == start - there).only_enforce_if(*alone)
        last = [placed, *(~each for each in after)]
        self._cp.add(self._home[part.index] == start + part.size + back).only_enforce_if(*last)

    def _keep_clear(self) -> None:
        intervals = [self._cp.new_fixed_size_interval_var(start, end - start, "") for start, end in self._problem.taken]
        for part in self._problem.parts:
            start, placed = self._model.starts[part.index], self._model.placed[part.index]
            if part.index not in self._leaves:
                intervals.append(self._cp.new_optional_fixed_size_interval_var(start, part.size, placed, ""))
                continue
            leaves, home = self._leaves[part.index], self._home[part.index]
            length = self._cp.new_int_var(0, self._span[1] - self._span[0], "")
            intervals.append(self._cp.new_optional_interval_var(leaves, length, home, placed, ""))
        self._cp.add_no_overlap(intervals)
