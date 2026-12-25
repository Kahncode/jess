"""What each task has left to place: its length, less its tasks' and what is pinned, and what it comes after."""

from collections import defaultdict
from dataclasses import dataclass
from uuid import UUID

from jess.solver.grid import step_after, step_before, steps_for
from jess.solver.types import Objective, Task, Week


@dataclass(frozen=True, slots=True)
class Load:
    task: Task
    steps: int
    splittable: bool
    # From the item it is under too
    objective: Objective | None
    after: frozenset[UUID]
    # The end of the pinned work it comes after
    earliest: int


class _Tasks:
    def __init__(self, week: Week, lo: int) -> None:
        self.by_id = {task.id: task for task in week.tasks}
        self.under: dict[UUID, list[Task]] = defaultdict(list)
        for task in week.tasks:
            if task.part_of is not None and task.part_of in self.by_id and task.part_of != task.id:
                self.under[task.part_of].append(task)
        self.pinned: dict[UUID, list[tuple[int, int]]] = defaultdict(list)
        for block in week.pinned:
            if step_after(block.ends_at) > lo:
                self.pinned[block.task_id].append((step_before(block.starts_at), step_after(block.ends_at)))

    def left(self, task: Task) -> int | None:
        """The steps to place; None when its length isn't known, nor that of tasks under it."""
        under, pins = self.under[task.id], self.pinned[task.id]
        if task.minutes is None:
            return 0 if under or pins else None
        if not under and pins and not task.splittable:
            # The length you gave the block is the one you want
            return 0
        minutes = task.minutes - sum(each.minutes or 0 for each in under)
        return max(0, steps_for(max(0, minutes)) - sum(end - start for start, end in pins))

    def objective(self, task: Task) -> Objective | None:
        """Its own, or that of what it is under: the one that comes first."""
        found, seen = [], set()
        each: Task | None = task
        while each is not None and each.id not in seen:
            seen.add(each.id)
            found.append(each.objective)
            each = self.by_id.get(each.part_of) if each.part_of else None
        return next((which for which in Objective if which in found), None)

    def with_under(self, task_id: UUID) -> set[UUID]:
        found, left = set(), [task_id]
        while left:
            each = left.pop()
            if each not in found:
                found.add(each)
                left += [task.id for task in self.under[each]]
        return found


def _awaited(tasks: _Tasks, task: Task) -> set[UUID]:
    """What it comes after, with the tasks under that, but for itself and its own when it is one of them."""
    own = tasks.with_under(task.id)
    found = set(task.waits_for)
    for waited in task.waits_for - own:
        found |= tasks.with_under(waited) - own
    return found


def loads_of(week: Week, lo: int) -> tuple[list[Load], dict[UUID, frozenset[UUID]]]:
    """The work to place, each after what it waits for, and the tasks that can't be, with what they wait for."""
    tasks = _Tasks(week, lo)
    left = {task.id: tasks.left(task) for task in week.tasks}
    blocked: dict[UUID, frozenset[UUID]] = {each: frozenset() for each, steps in left.items() if steps is None}
    waiting = {task.id: _awaited(tasks, task) for task in week.tasks if left[task.id]}
    settled = {each for each, steps in left.items() if steps == 0}
    loads: list[Load] = []
    while ready := [each for each, awaited in waiting.items() if awaited <= settled]:
        for each in ready:
            task, steps = tasks.by_id[each], left[each] or 0
            awaited = waiting.pop(each)
            settled.add(each)
            earliest = max((end for one in awaited for _, end in tasks.pinned[one]), default=lo)
            after = frozenset(one for one in awaited if left[one])
            splittable = task.splittable or bool(tasks.under[each])
            loads.append(Load(task, steps, splittable, tasks.objective(task), after, max(lo, earliest)))
    return loads, blocked | {each: frozenset(awaited - settled) for each, awaited in waiting.items()}
