"""
What fits neither before nor after your time off (features §7b): one question, for a kind of thing you said may ask.

Pure, as `offers`. Whether a task is of that kind is asked of a model first (`time_off.asks`): until it said so, nothing
is offered.
"""

from collections.abc import Collection, Iterable
from datetime import timedelta
from uuid import UUID

from jess.commands.planning.beside import Hold, left_to_plan, place_within
from jess.commands.planning.gathering import Gathered, task_block
from jess.commands.planning.late import late_blocks
from jess.commands.planning.offers import (
    NoPlace,
    Offer,
    WhyOffered,
    about_task,
    added,
    all_blocks,
    due_soon,
    moved,
)
from jess.commands.scheduling import spans
from jess.solver.types import Span

# Nothing is asked about a time that begins before you could answer
_NOTICE = timedelta(hours=1)


def fits_nowhere(found: Offer | NoPlace | None) -> bool:
    """Not before its due date, whatever moves. A time that one exception to a rule gives comes first."""
    if isinstance(found, NoPlace):
        return found.rule_id is None
    return found is not None and found.why in {WhyOffered.LATE, WhyOffered.FULL} and (found.slipped or not found.moves)


def or_in_time_off(gathered: Gathered, item_id: UUID, found: Offer | NoPlace | None) -> Offer | NoPlace | None:
    """What was found, or else the question whether it may be during your time off."""
    if found is None or not fits_nowhere(found) or due_soon(gathered, item_id) is None:
        return found
    slipped = isinstance(found, Offer) and found.slipped
    asked = _question(gathered, item_id)
    return found if asked is None else asked.model_copy(update={"slipped": slipped})


def to_look_into(gathered: Gathered, item_ids: Iterable[UUID]) -> dict[UUID, tuple[str, ...]]:
    """Of these tasks, those that may have to ask, with the kinds nobody said yet whether they are of."""
    found = {}
    for each in item_ids:
        words = tuple(one.kind.words for one in gathered.asking.get(each, ()) if one.is_it is None)
        if words and due_soon(gathered, each) and (left_to_plan(gathered, each) or late_blocks(gathered, each)):
            found[each] = words
    return found


def but_for(offers: Iterable[Offer | NoPlace], looking: Collection[UUID]) -> list[Offer | NoPlace]:
    """Without what fits nowhere while it isn't known yet whether it may ask: one card, and the right one."""
    return [each for each in offers if each.item_id not in looking or not fits_nowhere(each)]


def _question(gathered: Gathered, item_id: UUID) -> Offer | None:
    late = late_blocks(gathered, item_id)
    if len(late) > 1:
        # Several times would be more than one yes says
        return None
    minutes = _length(task_block(late[0])) if late else left_to_plan(gathered, item_id)
    others = all_blocks(gathered, {each.id for each in late})
    soon = spans.Span(gathered.week.now + _NOTICE, gathered.horizon.ends_at)
    if not minutes or soon.starts_at >= soon.ends_at:
        return None
    for asking in (each for each in gathered.asking.get(item_id, ()) if each.is_it):
        where = spans.meeting(asking.spans, (soon,))
        for hold in (Hold.ALL, Hold.HOURS, Hold.NONE):
            if not where or not (places := place_within(gathered, item_id, minutes, where, others, hold)):
                continue
            moves = (moved(gathered, late[0], places[0]),) if late else added(gathered, item_id, places)
            offer = about_task(gathered, item_id, WhyOffered.TIME_OFF, moves)
            said = {"asks_as": asking.kind.words, "off_from": asking.starts_at}
            return offer.model_copy(update=said)
    return None


def _length(block: Span) -> int:
    return -(-int((block.ends_at - block.starts_at).total_seconds()) // 60)
