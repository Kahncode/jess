"""A task as blocks of a fixed size: one, or several when it can be split. Two that touch are one block in the plan."""

from uuid import UUID

from jess.solver.grid import STEP_MINUTES, Range, Ranges, overlap, step_after, step_before
from jess.solver.rules import applying
from jess.solver.types import LongestTask, LongestWithoutBreak, Week
from jess.solver.work import Load

# The least worth sitting down for, and the usual size of a part of longer work
_LEAST, _USUAL, _LONG = 30 // STEP_MINUTES, 60 // STEP_MINUTES, 120 // STEP_MINUTES
_MOST_PARTS = 12


def _blocks(week: Week, task_id: UUID, lo: int, taken: Ranges) -> tuple[list[Range], list[Range]]:
    """The current plan's, still to come, in order: those that can stay, and those something else has taken."""
    blocks = [(step_before(e.starts_at), step_after(e.ends_at)) for e in week.current if e.task_id == task_id]
    blocks = sorted(each for each in blocks if each[0] >= lo)
    return [e for e in blocks if not overlap(*e, taken)], [e for e in blocks if overlap(*e, taken)]


def longest_part(week: Week, task_id: UUID, steps: int, *, must_hold: bool = False) -> int:
    """The most a part of so much work may be, to keep the rules on one go by itself, or those that `must_hold`."""
    rules = applying(week, task_id, LongestTask, LongestWithoutBreak)
    most = [rule.minutes // STEP_MINUTES for rule, cost in rules if cost is None or not must_hold]
    return max(1, min([*most, steps]))


def least_part(steps: int, longest: int) -> int:
    """The smallest part of so much work: the rest of it may be shorter than usual."""
    return min(_LEAST, longest, steps)


def cut(steps: int, longest: int) -> tuple[int, ...]:
    """So much work as parts of the usual size."""
    count = min(_MOST_PARTS, max(1, steps // (_USUAL if steps > _LONG else _LEAST)))
    count = max(count, -(-steps // longest))
    size, more = divmod(steps, count)
    return tuple(size + 1 if index < more else size for index in range(count))


def has_room(ranges: Ranges, steps: int, least: int) -> bool:
    """Whether so much work fits in the ranges, in parts no smaller than the least but for the last."""
    lengths = [end - start for start, end in ranges]
    left = steps - sum(each for each in lengths if each >= least)
    return left <= 0 or (left < least and any(left <= each < least for each in lengths))


def parts_of(week: Week, load: Load, lo: int, taken: Ranges) -> tuple[int, ...]:
    """
    The sizes of its parts: the current plan's blocks when they are what is left to do, so that they can stay.

    Each can keep the rules on one go by itself. What may touch, and at what cost, is for `jess.solver.score`. When the
    free time has no room for these sizes, `jess.solver.fitting` finds others.
    """
    if not load.splittable:
        return (load.steps,)
    longest = longest_part(week, load.task.id, load.steps)
    stay, lost = _blocks(week, load.task.id, lo, taken)
    # Those to place again come last: parts are in order, so the others can stay
    current = tuple(end - start for start, end in (*stay, *lost))
    if sum(current) == load.steps and max(current) <= longest:
        return current
    return cut(load.steps, longest)


def current_starts(week: Week, task_id: UUID, sizes: tuple[int, ...], lo: int, taken: Ranges) -> list[int | None]:
    """Where the current plan has each part: its blocks filled one after the other."""
    blocks, _ = _blocks(week, task_id, lo, taken)
    if len(sizes) == 1:
        return [blocks[0][0] if blocks else None]
    found: list[int | None] = []
    for size in sizes:
        while blocks and blocks[0][0] + size > blocks[0][1]:
            blocks.pop(0)
        if not blocks:
            found.append(None)
            continue
        start, end = blocks[0]
        found.append(start)
        blocks[0] = (start + size, end)
    return found
