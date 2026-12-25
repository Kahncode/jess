"""
The way to a task that has a place, and back: time with nothing else in it.

Two tasks near each other, one right after the other, share a trip: only the way between them is needed. So is it for
the parts of one task. The trips of your appointments aren't here: they are taken time.
"""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from uuid import UUID

from jess.solver.grid import Range, Ranges, merged, overlap, steps_for
from jess.solver.pauses import Work
from jess.solver.types import Week
from jess.solver.work import Load


@dataclass(frozen=True)
class Travel:
    """In steps, by unit. Those without a way to go aren't in it."""

    there: dict[int, int] = field(default_factory=dict)
    back: dict[int, int] = field(default_factory=dict)
    # The way from one to the other
    near: dict[tuple[int, int], int] = field(default_factory=dict)

    def __bool__(self) -> bool:
        return bool(self.there or self.back)

    def before(self, block: Work) -> int:
        return self.there.get(block.unit, 0) if block.unit is not None else 0

    def after(self, block: Work) -> int:
        return self.back.get(block.unit, 0) if block.unit is not None else 0

    def around(self, blocks: Sequence[Work]) -> Iterator[Range]:
        """Each block with its own way there and back."""
        for each in blocks:
            yield each.start - self.before(each), each.end + self.after(each)

    def widened(self, taken: Ranges, unit: int) -> Ranges:
        """What is taken, as a block of the unit with a trip of its own has to stay clear of it."""
        there, back = self.there.get(unit, 0), self.back.get(unit, 0)
        return merged((start - back, end + there) for start, end in taken)

    def fits(self, one: Work | None, other: Work | None, taken: Ranges, lo: int) -> bool:
        """Whether there is time for the trips between two blocks with none between them; None: before the first, after the last."""
        if one and other and one.unit is not None and other.unit is not None:
            way = self.near.get((one.unit, other.unit))
            if way is not None and other.start - one.end >= way and not overlap(one.end, other.start, taken):
                return True
        back = self.after(one) if one else 0
        there = self.before(other) if other else 0
        if one and other and other.start - one.end < back + there:
            return False
        if one and back and overlap(one.end, one.end + back, taken):
            return False
        leaves = other.start - there if other else lo
        return not (other and there) or (leaves >= lo and not overlap(leaves, other.start, taken))


def travel_of(week: Week, loads: Sequence[Load]) -> Travel:
    index_of: dict[UUID, int] = {load.task.id: index for index, load in enumerate(loads)}
    there = {i: steps_for(load.task.travel_there) for i, load in enumerate(loads) if load.task.travel_there}
    back = {i: steps_for(load.task.travel_back) for i, load in enumerate(loads) if load.task.travel_back}
    near = {(index, index): 0 for index in {*there, *back}}
    for each in week.near:
        if each.one in index_of and each.other in index_of:
            one, other = index_of[each.one], index_of[each.other]
            near |= dict.fromkeys(((one, other), (other, one)), steps_for(each.minutes))
    return Travel(there, back, near)
