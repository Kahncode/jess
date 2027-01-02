"""
What is left for you of something you never get to, once Jess prepared the rest (features §11, D196): its steps.

They are tasks under it, so its length and its next step are those of your part. Jess adding them is nothing that
happened to it (`touches.added_by_work`), and no work is offered on them.
"""

from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.captures.reading import Name
from jess.commands.items.change import ChangeItem
from jess.commands.items.common import OPEN_STATUSES, OriginKind, Owner, lock_tree, quoted
from jess.commands.items.create import CreateItem, example_item
from jess.commands.items.lifecycle import Drop
from jess.commands.layer import Command, Done
from jess.commands.learning.splitting import to_split
from jess.commands.slow_burn.finding import is_never_got_to
from jess.db.item_models import Item


class StepLeft(BaseModel):
    """Something only the user can do, and about how long it takes them."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    title: Name
    minutes: Annotated[int, Field(ge=1, le=480)]


StepsLeft = Annotated[tuple[StepLeft, ...], Field(max_length=10)]


async def steps_left(session: AsyncSession, item_id: UUID) -> list[UUID]:
    """Those of an earlier work on it, still to do."""
    query = select(Item.id).where(Item.parent_id == item_id, Item.origin_kind == OriginKind.JESS_LEFT)
    return list(await session.scalars(query.where(Item.status.in_(OPEN_STATUSES)).order_by(Item.id)))


async def may_leave_steps(session: AsyncSession, item_id: UUID) -> bool:
    """You never get to it, or it has such steps already, which new ones then replace."""
    return bool(await steps_left(session, item_id)) or await is_never_got_to(session, item_id)


class LeaveSteps(Command[None]):
    """Write what is left for you as the steps of the task, in the place of those left before."""

    command = "slow_burn.leave_steps"
    item_id: UUID
    steps: Annotated[StepsLeft, Field(min_length=1)]
    # Whoever wrote them read someone else's words
    tainted: bool = False

    async def apply(self, session: AsyncSession) -> Done[None]:
        await lock_tree(session)
        item = await to_split(session, self.item_id)
        title, space_id, had_length = item.title, item.space_id, item.estimate_min is not None
        given = {"due": item.due, "priority": item.priority, "tainted": self.tainted or item.tainted}
        for before in await steps_left(session, self.item_id):
            await Drop(item_id=before).apply(session)
        for step in self.steps:
            new = CreateItem(
                title=step.title,
                parent_id=self.item_id,
                owner=Owner.YOU,
                estimate_min=step.minutes,
                origin_kind=OriginKind.JESS_LEFT,
                origin_ref=self.item_id,
                **given,
            )
            await new.apply(session)
        if had_length:
            # It counted what Jess did since: as an objective, it would get that time beside its steps'
            length = sum(step.minutes for step in self.steps)
            await ChangeItem(item_id=self.item_id, estimate_min=length).apply(session)
        steps = "1 step" if len(self.steps) == 1 else f"{len(self.steps)} steps"
        return Done(f"Left you {steps} of {quoted(title)}", None, space_id=space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        item = await example_item(session, "Renew the passport", estimate_min=120)
        steps = (StepLeft(title="Take the photo", minutes=20), StepLeft(title="Sign the form", minutes=5))
        return cls(item_id=item.id, steps=steps)
