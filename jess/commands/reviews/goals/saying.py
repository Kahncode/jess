"""Your word on how an objective of the last quarter ended, in the place of what was found."""

import uuid
from typing import Self
from uuid import UUID

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.goals.views import read_all
from jess.commands.items.change import ChangeItem
from jess.commands.items.common import OPEN_STATUSES, Status, get_item, quoted
from jess.commands.items.lifecycle import Complete
from jess.commands.layer import Command, Done, NotFoundError
from jess.commands.reviews.goals.quarters import HowItWent, Quarters, looked_back_on, read_said
from jess.commands.reviews.kinds import ReviewKind, quarter_name
from jess.commands.reviews.last_week import has_more
from jess.commands.reviews.rows import get_open
from jess.db.review_models import ReviewGoal
from jess.db.user import require_user

HOW_WORDS = {
    HowItWent.REACHED: "reached",
    HowItWent.PARTLY_REACHED: "partly reached",
    HowItWent.NOT_REACHED: "not reached",
}


class NotOfTheQuarterError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("That isn't an objective of the last quarter")


async def keep_word(session: AsyncSession, review_id: UUID, item_id: UUID, how: HowItWent) -> None:
    ids = {"id": uuid.uuid7(), "user_id": await require_user(session), "review_id": review_id, "item_id": item_id}
    said = insert(ReviewGoal).values(**ids, said=how)
    await session.execute(said.on_conflict_do_update(index_elements=["review_id", "item_id"], set_={"said": how}))


class SayHowItWent(Command[None]):
    """
    What you say came of an objective of the last quarter.

    One you say was reached is finished, and one you say wasn't is open again. With open tasks in it, it only has your
    word: what is left of it stays as it is.
    """

    command = "reviews.say_how_it_went"
    review_id: UUID
    item_id: UUID
    how: HowItWent

    async def apply(self, session: AsyncSession) -> Done[None]:
        review = await get_open(session, self.review_id, ReviewKind.GOALS)
        quarters, item = Quarters.of(review.for_day), await get_item(session, self.item_id)
        said = await read_said(session, review)
        if item.id not in looked_back_on(await read_all(session), quarters, said):
            raise NotOfTheQuarterError
        await keep_word(session, review.id, item.id, self.how)
        if self.how is HowItWent.REACHED and item.status in OPEN_STATUSES and not await has_more(session, item.id):
            await Complete(item_id=item.id).apply(session)
        elif self.how is not HowItWent.REACHED and item.status == Status.DONE:
            back = Status.IN_PROGRESS if self.how is HowItWent.PARTLY_REACHED else Status.NOT_STARTED
            await ChangeItem(item_id=item.id, status=back).apply(session)
        summary = f"{quoted(item.title)}, in {quarter_name(quarters.last)}: {HOW_WORDS[self.how]}"
        return Done(summary, None, space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.reviews.goals.examples import example_goals_review  # noqa: PLC0415 - it opens a review

        found = await example_goals_review(session)
        return cls(review_id=found.review_id, item_id=found.objective, how=HowItWent.REACHED)
