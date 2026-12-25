"""
A split task cut again to the time a plan leaves it.

Its parts have a fixed size while the week is planned (`jess.solver.splitting`). When they don't all fit, the free time
decides their size instead: each free range is filled, in order of time, as far as the rules let it.
"""

from collections.abc import Iterator
from time import monotonic

from jess.solver.first_plan import Builder, Place, in_order
from jess.solver.grid import Range, without
from jess.solver.placing import legal_starts
from jess.solver.problem import Part, Problem, Unit, made_again
from jess.solver.score import Starts, score
from jess.solver.splitting import cut, least_part, longest_part
from jess.solver.types import Week

# In time and by every rule first; then at the cost of the soft ones; then late
_PASSES = ((False, 0), (False, None), (True, None))


class _Filler:
    """
    Fills the free time around a plan with one task.

    In parts of the usual size, or `whole`: as long as the free time and the rules that must hold let them be.
    """

    def __init__(self, week: Week, problem: Problem, builder: Builder, unit: Unit, *, whole: bool) -> None:
        self._week, self._problem, self._builder, self._unit = week, problem, builder, unit
        self._task = next(each for each in week.tasks if each.id == unit.task_id)
        self._like = problem.parts[unit.parts[0]]
        self._parts: dict[int, Part] = {}
        self.left = sum(problem.parts[each].size for each in unit.parts)
        self._longest = longest_part(week, unit.task_id, self.left, must_hold=whole)
        self._whole = whole
        self.found: list[Range] = []

    @property
    def _least(self) -> int:
        return least_part(self.left, self._longest)

    def _part(self, size: int) -> Part:
        """One of this size, anywhere it may be."""
        if size not in self._parts:
            period = self._problem.lo, self._problem.hi
            starts, soft = legal_starts(self._week, self._task, size, period, self._problem.taken)
            self._parts[size] = Part(self._like.index, self._unit.index, size, starts, soft, None, 0)
        return self._parts[size]

    def _free(self) -> tuple[Range, ...]:
        """Where the smallest part may be."""
        least = self._least
        room = tuple((first, last - 1 + least) for first, last in self._part(least).starts)
        return tuple(each for each in without(room, self._builder.taken()) if each[1] - each[0] >= least)

    def _largest_in(self, room: Range, earliest: int, *, late: bool, most: int | None) -> tuple[Part, Place] | None:
        """The largest part that has a place there, beside those it has already."""
        there = sum(size for start, size in self.found if room[0] <= start < room[1])
        most_there = min(self.left, room[1] - max(room[0], earliest) - there)
        if most_there < max(1, self._least):
            return None
        largest = min(most_there, self._longest) if self._whole else cut(most_there, self._longest)[0]
        for size in range(largest, self._least - 1, -1):
            part = self._part(size)
            place = self._builder.best(part, earliest, ((room[0], room[1] - size + 1),))
            if place and (late or not place.late) and (most is None or place.cost <= most):
                return part, place
        return None

    def fill(self, earliest: int) -> None:
        for late, most in _PASSES:
            least = 0
            # The little that is left may fit where there was no room for a part
            while self.left and self._least != least:
                least = self._least
                for room in self._free():
                    while found := self._largest_in(room, earliest, late=late, most=most):
                        part, place = found
                        self._builder.put(part, place.start)
                        self.found.append((place.start, part.size))
                        self.left -= part.size


def fitted(week: Week, problem: Problem, starts: Starts, unit: Unit) -> tuple[Problem, Starts] | None:
    """The plan with all of the task placed again, in parts the free time has room for; None when it has none."""
    first, last = unit.parts[0], unit.parts[-1] + 1
    others = (*starts[:first], *([None] * len(unit.parts)), *starts[last:])
    earliest = Builder(problem, others).earliest(unit)
    if not unit.splittable or earliest is None:
        return None
    filler = _Filler(week, problem, Builder(problem, others), unit, whole=False)
    steps = filler.left
    filler.fill(earliest)
    # Longer parts than a rule that may give way asks, when only they leave no time between them
    if filler.left and longest_part(week, unit.task_id, steps) < longest_part(
        week, unit.task_id, steps, must_hold=True
    ):
        whole = _Filler(week, problem, Builder(problem, others), unit, whole=True)
        whole.fill(earliest)
        filler = min(filler, whole, key=lambda each: each.left)
    if not filler.found:
        return None
    found = sorted(filler.found)
    rest = cut(filler.left, longest_part(week, unit.task_id, filler.left)) if filler.left else ()
    sizes = (*(size for _, size in found), *rest)
    placed = (*starts[:first], *(start for start, _ in found), *([None] * len(rest)), *starts[last:])
    return made_again(week, problem, unit, sizes), placed


def _steps(problem: Problem, starts: Starts, index: int) -> int:
    """How much of the task is in the plan."""
    return sum(problem.parts[each].size for each in problem.units[index].parts if starts[each] is not None)


def _tries(week: Week, problem: Problem, starts: Starts, unit: Unit) -> Iterator[tuple[Problem, Starts]]:
    """With all the others in place, then with those that matter less making room."""
    order = in_order(problem)
    later = {part for each in order[order.index(unit) + 1 :] for part in each.parts}
    without_later = tuple(None if index in later else start for index, start in enumerate(starts))
    for others in dict.fromkeys((starts, without_later)):
        found = fitted(week, problem, others, unit)
        if found and _steps(*found, unit.index) > _steps(problem, starts, unit.index):
            builder = Builder(*found)
            for each in in_order(found[0]):
                builder.fill(each)
            yield found[0], tuple(builder.starts)


def fit_split_tasks(week: Week, problem: Problem, starts: Starts, deadline: float) -> tuple[Problem, Starts]:
    """The plan with the split tasks it leaves out cut to the time there is, when that makes it better."""
    best = score(problem, starts)
    for index in [unit.index for unit in in_order(problem) if unit.splittable]:
        unit = problem.units[index]
        if monotonic() >= deadline:
            break
        if all(starts[each] is not None for each in unit.parts):
            continue
        for found in _tries(week, problem, starts, unit):
            if (new := score(*found)) < best:
                best, (problem, starts) = new, found
                break
    return problem, starts
