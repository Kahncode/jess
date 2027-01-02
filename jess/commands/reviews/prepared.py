"""What Jess prepared on something you never get to, and what is left for you (features §11, D196), at its loose end."""

from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import OPEN_STATUSES, ItemRef, OriginKind
from jess.commands.items.next_step import Tree
from jess.commands.runs.registry import RunResult
from jess.db.item_models import Item
from jess.db.item_work_models import ItemWork
from jess.db.time_models import Run
from jess.db.work_offer_models import TAKEN, WorkOffer


class Prepared(BaseModel):
    # What is ready, each in words that start with a verb: "fill in the form". It is on the task
    ready: list[str]
    # What only you can do, in order
    left: list[ItemRef]
    # Someone else's words were read for it
    untrusted: bool


async def read_prepared(session: AsyncSession, tree: Tree, item_ids: list[UUID]) -> dict[UUID, Prepared]:
    """Of each that has some, for it and all that is in it."""
    above = {each: item_id for item_id in item_ids for each in (item_id, *tree.everything_under(item_id))}
    if not above:
        return {}
    work, offer = ItemWork, WorkOffer
    query = select(work.item_id, offer.does, Run.tainted).join(offer, offer.id == work.offer_id)
    query = query.join(Run, Run.id == work.run_id).where(work.item_id.in_(above), offer.state.in_(TAKEN))
    # It ended as done, and you didn't say it was wrong
    query = query.where(work.state == "ended", Run.result == RunResult.DELIVER, work.corrected.is_(None))
    found: dict[UUID, Prepared] = {}
    for item_id, does, tainted in await session.execute(query.order_by(work.id)):
        prepared = found.setdefault(above[item_id], Prepared(ready=[], left=[], untrusted=False))
        if does not in prepared.ready:
            prepared.ready.append(does)
        prepared.untrusted |= tainted
    steps = select(Item.id, Item.title).where(Item.id.in_(above), Item.origin_kind == OriginKind.JESS_LEFT)
    for step_id, title in await session.execute(steps.where(Item.status.in_(OPEN_STATUSES)).order_by(Item.id)):
        if above[step_id] in found:
            found[above[step_id]].left.append(ItemRef(id=step_id, title=title))
    return found
