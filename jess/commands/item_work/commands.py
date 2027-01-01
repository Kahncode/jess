"""Work asked for: in a chat, for a task of yours too, or from the card of one Jess couldn't finish (features §9)."""

import uuid
from typing import Annotated, Self
from uuid import UUID

from pydantic import StringConstraints
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.item_work.cards import close_cards
from jess.commands.item_work.holding import read_known
from jess.commands.item_work.keeping_up import let_go, look
from jess.commands.items.at_work import leave_to_agents
from jess.commands.items.change import ChangeItem
from jess.commands.items.common import OPEN_STATUSES, ItemDroppedError, ItemView, Owner, Status, get_item, quoted, view
from jess.commands.items.create import example_item
from jess.commands.items.lifecycle import Complete
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.series import clock
from jess.db.fencing import fence_of
from jess.db.item_work_models import ItemWork
from jess.db.user import require_user
from jess.db.work_offer_models import TAKEN, WorkOffer

Words = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4_000)]


class StartWork(Command[ItemView]):
    """
    Work on a task now, or as soon as nothing holds it: finish it when it is Jess's, prepare what is asked when it is yours.

    In the place of the work under way on it, if any. One that is done opens again. A repeating one is worked on now too,
    beside its times: the next still has its own work.
    """

    command = "items.work"
    item_id: UUID
    # What to do, beyond what the task says
    asked: Words | None = None
    # Your own words, as found in your message
    said: Words | None = None
    # They say what is wrong with what Jess made
    not_right: bool = False
    # What the last work on it was asked, in the same words and with what their chat had read
    again: bool = False
    # The offer of Jess's it comes from, and the run that thought of it, whose sources it has
    offer_id: UUID | None = None
    thought_of_by: UUID | None = None

    async def apply(self, session: AsyncSession) -> Done[ItemView]:
        item = await get_item(session, self.item_id, lock=True)
        if item.status == Status.DROPPED:
            raise ItemDroppedError(item)
        await leave_to_agents(session, [item.id])
        last = await self._end_the_last(session)
        if item.status not in OPEN_STATUSES:
            await ChangeItem(item_id=item.id, status=Status.IN_PROGRESS).apply(session)
        values = {"id": uuid.uuid7(), "user_id": await require_user(session), "item_id": item.id}
        values |= await self._for_when(session, last)
        values |= {"together": item.owner == Owner.TOGETHER and self._goes_on_together(last)}
        values |= {"asked_by_run_id": self._asked_by(session), "asked": self.asked, "said": self.said}
        values |= {"offer_id": self.offer_id or (last.offer_id if last and (self.again or self.not_right) else None)}
        if self.again and last is not None:
            values |= {"asked_by_run_id": last.asked_by_run_id, "asked": last.asked, "said": last.said}
        await session.execute(insert(ItemWork).values(**values, prepares=item.owner != Owner.JESS))
        await look(session)
        words = "Went back to" if self.not_right else "Started on"
        return Done(f"{words} {quoted(item.title)}", view(await get_item(session, item.id)), space_id=item.space_id)

    def _goes_on_together(self, last: ItemWork | None) -> bool:
        """It takes the place of Jess's part, still under way, or makes it again."""
        return last is not None and last.together and (last.let_go or self.again or self.not_right)

    def _asked_by(self, session: AsyncSession) -> UUID | None:
        fence = fence_of(session)
        return self.thought_of_by or (None if fence is None else fence.run_id)

    async def _for_when(self, session: AsyncSession, last: ItemWork | None) -> dict[str, object]:
        """Of a repeating task: the time it is for, and whether that one is over, or none has come."""
        known = await read_known(session, [self.item_id])
        due, before = known.occurrence(self.item_id), None if last is None else last.occurrence_id
        beside = due is None or (self.not_right and before is not None and before != due)
        beside |= self.again and last is not None and last.off_schedule
        if known.repeats(self.item_id) and beside:
            return {"occurrence_id": before, "off_schedule": True}
        return {"occurrence_id": due}

    async def _end_the_last(self, session: AsyncSession) -> ItemWork | None:
        query = select(ItemWork).where(ItemWork.item_id == self.item_id).order_by(ItemWork.id.desc()).limit(1)
        last = await session.scalar(query.with_for_update().execution_options(populate_existing=True))
        if last is None:
            return None
        if self.not_right:
            await session.execute(update(ItemWork).where(ItemWork.id == last.id).values(corrected=self.said))
            # Its kind of work counts it as a no (`jess.commands.work_offers.kinds`)
            offer = update(WorkOffer).where(WorkOffer.id == last.offer_id, WorkOffer.state.in_(TAKEN))
            await session.execute(offer.values(corrected_at=clock.now()))
        if last.state == "ended":
            await close_cards(session, self.item_id, None)
        else:
            await let_go(session, last)
        return last

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        item = await example_item(session, "Find three gyms")
        await execute(session, Complete(item_id=item.id), actor=Actor.YOU)
        return cls(item_id=item.id, asked="Only those open on Sunday")
