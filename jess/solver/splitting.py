"""A task as blocks of a fixed size: one, or several when it can be split. Two that touch are one block in the plan."""

from dataclasses import dataclass

from jess.solver.grid import STEP_MINUTES, Range, Ranges, overlap, step_after, step_before
from jess.solver.rules import applying
from jess.solver.types import LongestTask, LongestWithoutBreak, Week
from jess.solver.work import Load

# The least worth sitting down for, and the usual size of a part of longer work
_LEAST, _USUAL, _LONG = 30 // STEP_MINUTES, 60 // STEP_MINUTES, 120 // STEP_MINUTES
_MOST_PARTS = 12


@dataclass(frozen=True, slots=True)
class Apart:
    sizes: tuple[int, ...]
    # The least time between two parts
    between: int


def _blocks(week: Week, load: Load, lo: int, taken: Ranges) -> tuple[list[Range], list[Range]]:
    """The current plan's, still to come, in order: those that can stay, and those something else has taken."""
    blocks = [(step_before(e.starts_at), step_after(e.ends_at)) for e in week.current if e.task_id == load.task.id]
    blocks = sorted(each for each in blocks if each[0] >= lo)
    return [e for e in blocks if not overlap(*e, taken)], [e for e in blocks if overlap(*e, taken)]


def parts_of(week: Week, load: Load, lo: int, taken: Ranges) -> Apart:
    """Its parts: the current plan's blocks when they are what is left to do, so that they can stay."""
    if not load.splittable:
        return Apart((load.steps,), 0)
    in_one_go = [rule.minutes // STEP_MINUTES for rule, _ in applying(week, load.task.id, LongestTask)]
    before_break = [rule.minutes // STEP_MINUTES for rule, _ in applying(week, load.task.id, LongestWithoutBreak)]
    longest = max(1, min([*in_one_go, *before_break, load.steps]))
    # Parts that touch would be one go
    between = 1 if in_one_go and load.steps > min(in_one_go) else 0
    stay, lost = _blocks(week, load, lo, taken)
    # Those to place again come last: parts are in order, so the others can stay
    current = tuple(end - start for start, end in (*stay, *lost))
    if sum(current) == load.steps and max(current) <= longest:
        return Apart(current, between)
    count = min(_MOST_PARTS, max(1, load.steps // (_USUAL if load.steps > _LONG else _LEAST)))
    count = max(count, -(-load.steps // longest))
    size, more = divmod(load.steps, count)
    return Apart(tuple(size + 1 if index < more else size for index in range(count)), between)


def current_starts(week: Week, load: Load, split: Apart, lo: int, taken: Ranges) -> list[int | None]:
    """Where the current plan has each part: its blocks filled one after the other."""
    blocks, _ = _blocks(week, load, lo, taken)
    if len(split.sizes) == 1:
        return [blocks[0][0] if blocks else None]
    found: list[int | None] = []
    for size in split.sizes:
        while blocks and blocks[0][0] + size > blocks[0][1]:
            blocks.pop(0)
        if not blocks:
            found.append(None)
            continue
        start, end = blocks[0]
        found.append(start)
        blocks[0] = (start + size + split.between, end)
    return found
