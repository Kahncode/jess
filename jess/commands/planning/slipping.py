"""
A new time for a task that slipped (features §12, D153): the first free one its hours and rules allow, before it is due.

Pure, as `offers`. What moves nothing else is `within_rules`, and needs no yes. All the rest is a card's to ask: another
task would have to move, the time is after its due date or against a rule, or these weeks have none left.
"""

import dataclasses
from collections.abc import Sequence
from uuid import UUID

from jess.commands.planning.beside import Hold, Places, left_to_plan, make_room, place_task
from jess.commands.planning.gathering import Gathered
from jess.commands.planning.offers import (
    NoPlace,
    Offer,
    OfferedMove,
    WhyOffered,
    about_task,
    added,
    all_blocks,
    due_soon,
    no_place,
    of_changes,
)
from jess.commands.planning.result import When
from jess.solver.types import TaskBlock


def new_times(gathered: Gathered, slipped: Sequence[UUID]) -> tuple[OfferedMove, ...]:
    """For all that find one by themselves, one after the other: what waits for another comes after it."""
    others, moves, left = all_blocks(gathered), [], list(slipped)
    while found := next(((each, places) for each in left if (places := by_itself(gathered, each, others))), None):
        item_id, places = found
        left.remove(item_id)
        moves += added(gathered, item_id, places)
        others += [TaskBlock(task_id=item_id, starts_at=each.starts_at, ends_at=each.ends_at) for each in places]
    return tuple(moves)


def by_itself(gathered: Gathered, item_id: UUID, others: Sequence[TaskBlock]) -> Places | None:
    """Free time to come, within every rule and before its due date. None: there is none, or it needs your yes."""
    due = gathered.wanted[item_id].due_at
    if (due is not None and due <= gathered.week.now) or waits(gathered, item_id, others):
        return None
    return place_task(gathered, item_id, others, Hold.ALL)[0]


def waits(gathered: Gathered, item_id: UUID, others: Sequence[TaskBlock]) -> bool:
    """For something unfinished that has no time to come: whatever its past times say, it isn't done."""
    planned = {each.task_id for each in others if each.ends_at > gathered.week.now}
    return bool({each for each in gathered.wanted[item_id].waits_for if each in gathered.wanted} - planned)


def for_slipped(gathered: Gathered, item_id: UUID, was: When | None = None) -> Offer | NoPlace | None:
    """What to ask about it. None: there is nothing to place, or it waits for something that has no time itself."""
    others = all_blocks(gathered)
    if not left_to_plan(gathered, item_id) or waits(gathered, item_id, others):
        return None
    if places := by_itself(gathered, item_id, others):
        return _offer(gathered, item_id, WhyOffered.PLACE, added(gathered, item_id, places), within_rules=True)
    due = gathered.wanted[item_id].due_at
    is_over = due is not None and due <= gathered.week.now
    if not is_over and (found := _in_time(gathered, item_id, others)) is not None:
        return found
    if is_over or due_soon(gathered, item_id) is not None:
        places = place_task(_whenever(gathered, item_id), item_id, others, Hold.ALL)[0]
        if places:
            return _offer(gathered, item_id, WhyOffered.LATE, added(gathered, item_id, places))
    nowhere = OfferedMove(block_id=None, item_id=item_id, title=gathered.titles[item_id], was=was, now=None)
    return _offer(gathered, item_id, WhyOffered.FULL, ()).model_copy(update={"stuck": (nowhere,)})


def _in_time(gathered: Gathered, item_id: UUID, others: Sequence[TaskBlock]) -> Offer | NoPlace | None:
    """Before its due date: something else moves, a "when possible" rule gives way, or one exception is allowed."""
    if changes := make_room(gathered, item_id):
        return _offer(gathered, item_id, WhyOffered.ROOM, of_changes(gathered, changes))
    places, plan = place_task(gathered, item_id, others, Hold.NONE)
    if places:
        return _offer(gathered, item_id, WhyOffered.PLACE, added(gathered, item_id, places))
    out = plan.not_placed[0] if plan and plan.not_placed else None
    if out is None or out.way_out is None or due_soon(gathered, item_id) is None:
        return None
    return no_place(gathered, item_id, left_to_plan(gathered, item_id), out, others)


def _offer(
    gathered: Gathered, item_id: UUID, why: WhyOffered, moves: tuple[OfferedMove, ...], *, within_rules: bool = False
) -> Offer:
    offer = about_task(gathered, item_id, why, moves)
    return offer.model_copy(update={"slipped": True, "within_rules": within_rules})


def _whenever(gathered: Gathered, item_id: UUID) -> Gathered:
    """As if it had no due date."""
    tasks = tuple(each.model_copy(update={"due": None}) if each.id == item_id else each for each in gathered.week.tasks)
    return dataclasses.replace(gathered, week=gathered.week.model_copy(update={"tasks": tasks}))
