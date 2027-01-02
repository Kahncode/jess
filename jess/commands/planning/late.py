"""What is planned after its due date (features §7): the times before it, if there are any. Pure, as `offers`."""

import dataclasses
from uuid import UUID

from jess.commands.planning.beside import Hold, is_free, left_to_plan, place_block, place_task
from jess.commands.planning.blocks import BlockNow
from jess.commands.planning.gathering import Gathered, task_block
from jess.commands.planning.offers import (
    Offer,
    OfferedMove,
    WhyOffered,
    about_task,
    all_blocks,
    due_soon,
    lasting,
    moved,
)
from jess.commands.scheduling import spans


def late_blocks(gathered: Gathered, item_id: UUID) -> list[BlockNow]:
    """Those that may move, and end after its due date."""
    due = due_soon(gathered, item_id)
    return [each for each in gathered.movable if each.item_id == item_id and due and task_block(each).ends_at > due]


def for_late(gathered: Gathered, item_id: UUID) -> Offer | None:
    """The next free time before it for each; or the one rule to break; or that there is no time left."""
    if not (late := late_blocks(gathered, item_id)):
        return None
    offer = about_task(gathered, item_id, WhyOffered.LATE)
    if moves := _in_time(gathered, late):
        return offer.model_copy(update={"moves": moves})
    if found := _with_an_exception(gathered, item_id, late):
        rule_id, move = found
        return offer.model_copy(update={"moves": (move,), "rule_id": rule_id})
    return offer.model_copy(update={"stuck": tuple(moved(gathered, each, None) for each in late)})


def _in_time(gathered: Gathered, late: list[BlockNow]) -> tuple[OfferedMove, ...]:
    others, moves = all_blocks(gathered, {each.id for each in late}), []
    for block in late:
        if not (places := place_block(gathered, block, others)):
            return ()
        others.append(
            task_block(block).model_copy(update={"starts_at": places[0].starts_at, "ends_at": places[0].ends_at})
        )
        moves.append(moved(gathered, block, places[0]))
    return tuple(moves)


def _with_an_exception(gathered: Gathered, item_id: UUID, late: list[BlockNow]) -> tuple[UUID, OfferedMove] | None:
    """For one block: several in parts would be more than one yes says."""
    if len(late) != 1:
        return None
    current = tuple(each for each in gathered.week.current if each != task_block(late[0]))
    movable = tuple(each for each in gathered.movable if each != late[0])
    alone = dataclasses.replace(gathered, movable=movable, week=gathered.week.model_copy(update={"current": current}))
    plan = place_task(alone, item_id, all_blocks(alone), Hold.HOURS)[1]
    way = plan.not_placed[0].way_out if plan and plan.not_placed else None
    if way is None:
        return None
    at = lasting(way.starts_at, left_to_plan(alone, item_id))
    span, due = spans.Span(at.starts_at, at.ends_at), due_soon(gathered, item_id)
    if due is None or at.ends_at > due or not is_free(alone, item_id, span):
        return None
    return gathered.origins[way.rule_id], moved(gathered, late[0], span)
