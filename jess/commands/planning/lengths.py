"""
How much of each task is left to plan (features §7): its length, less what its blocks took already.

The length is Jess's own, from what was said and how long such things take you (D201). A block you gave another length
keeps it (`jess.solver`: a pinned block of a task that isn't split is all it gets).
"""

from collections import defaultdict
from collections.abc import Callable, Sequence
from datetime import datetime
from uuid import UUID

from jess.commands.pace.ratios import corrected
from jess.commands.planning.blocks import BlockNow
from jess.commands.planning.tasks import Wanted


def lengths(  # noqa: C901 - one rule each for a task and for what it is under
    wanted: Sequence[Wanted],
    blocks: Sequence[BlockNow],
    ends_at: datetime,
    now: datetime,
    skipped: Callable[[Wanted], bool],
) -> dict[UUID, int | None]:
    """
    The minutes of each task to give the solver, its blocks still to come included. Those left out have nothing to plan.

    None: its length isn't known, or, for one with tasks under it, there is nothing beyond theirs.
    """
    mine: dict[UUID, list[BlockNow]] = defaultdict(list)
    for block in blocks:
        mine[block.item_id].append(block)
    found: dict[UUID, int | None] = {}
    under: dict[UUID, list[Wanted]] = defaultdict(list)
    for each in wanted:
        if each.part_of is not None:
            under[each.part_of].append(each)
        if not each.has_tasks and not skipped(each) and _to_plan(each, mine[each.id], ends_at, now):
            found[each.id] = _of_task(each, mine[each.id], ends_at, now)

    def of_whole(each: Wanted) -> None:
        """Those under it first."""
        for child in under[each.id]:
            if child.has_tasks:
                of_whole(child)
        planned = [child for child in under[each.id] if child.id in found]
        gone = _minutes([b for b in mine[each.id] if _over(b, now) or _after(b, ends_at)])
        beyond = (each.estimate or 0) - each.elsewhere - sum(child.estimate or 0 for child in under[each.id])
        rest = (corrected(beyond, each.ratio) if beyond > 0 else 0) - gone
        if skipped(each) or (rest <= 0 and not planned):
            return
        found[each.id] = max(0, rest) + sum(found[child.id] or 0 for child in planned) or None

    for each in wanted:
        if each.has_tasks and each.part_of is None:
            of_whole(each)
    order = [each.id for each in wanted if each.id in found]
    return {each: found[each] for each in order}


def lengths_later(
    wanted: Sequence[Wanted],
    blocks: Sequence[BlockNow],
    ends_at: datetime,
    now: datetime,
    later: Callable[[Wanted], bool],
) -> dict[UUID, int]:
    """What is left to do of each task that comes after the weeks planned, without the blocks it has in them."""
    found = lengths(wanted, blocks, ends_at, now, skipped=lambda each: not later(each))
    under: dict[UUID, int] = defaultdict(int)
    for each in wanted:
        if each.part_of is not None:
            under[each.part_of] += found.get(each.id) or 0
    kept: dict[UUID, list[BlockNow]] = defaultdict(list)
    for block in blocks:
        if not _over(block, now) and not _after(block, ends_at):
            kept[block.item_id].append(block)
    left = {
        each.id: (found.get(each.id) or 0) - under[each.id] - _minutes(kept[each.id])
        for each in wanted
        # The length you gave the block of one that isn't split is the one you want
        if each.splittable or each.has_tasks or not kept[each.id]
    }
    return {each: minutes for each, minutes in left.items() if minutes > 0}


def _over(block: BlockNow, now: datetime) -> bool:
    return block.ends_at is not None and block.ends_at <= now


def _after(block: BlockNow, ends_at: datetime) -> bool:
    """In a week after those planned: it stays, and is time planned for its task."""
    return block.starts_at is not None and block.starts_at >= ends_at


def _minutes(blocks: Sequence[BlockNow]) -> int:
    lasts = [b.ends_at - b.starts_at for b in blocks if b.starts_at is not None and b.ends_at is not None]
    return int(sum(each.total_seconds() for each in lasts)) // 60


def _to_plan(wanted: Wanted, blocks: Sequence[BlockNow], ends_at: datetime, now: datetime) -> bool:
    """Not one you put on a day alone, nor one that is planned later already."""
    if any(block.on_date is not None for block in blocks):
        return False
    later = [block for block in blocks if _after(block, ends_at)]
    if not later:
        return True
    return wanted.splittable and (wanted.length or 0) > _minutes(
        [*later, *(block for block in blocks if _over(block, now))]
    )


def _of_task(wanted: Wanted, blocks: Sequence[BlockNow], ends_at: datetime, now: datetime) -> int | None:
    """
    The time of a splittable task's past blocks is done.

    One that has had all its time and isn't finished slipped: its last block is planned again, as the whole of a task that isn't split is.
    """
    if wanted.length is None or not wanted.splittable or wanted.repeats:
        return wanted.length
    past = [block for block in blocks if _over(block, now)]
    left = wanted.length - _minutes(past) - _minutes([block for block in blocks if _after(block, ends_at)])
    if left > 0 or not past:
        return max(1, left)
    pinned = [block for block in blocks if block.pinned and not _over(block, now) and not _after(block, ends_at)]
    return max(1, _minutes(pinned) or _minutes(past[-1:]))
