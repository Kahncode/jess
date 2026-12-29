"""The review ends: done, or skipped for that week. Its card goes with it, and both are undone together."""

from typing import Self
from uuid import UUID

from sqlalchemy import func, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Command, Done
from jess.commands.reviews.asking import About
from jess.commands.reviews.card import close_card
from jess.commands.reviews.loose_ends import read_loose_ends
from jess.commands.reviews.rows import ReviewState, get_open
from jess.commands.slow_burn.commands import PassOver
from jess.db.review_models import WeeklyReview


async def _end(session: AsyncSession, review_id: UUID, state: ReviewState, *, with_card: bool = True) -> WeeklyReview:
    review = await get_open(session, review_id)
    ended = update(WeeklyReview).where(WeeklyReview.id == review.id)
    await session.execute(ended.values(state=state, ended_at=func.now()))
    if with_card:
        await close_card(session, review.id)
    return review


class FinishReview(Command[None]):
    """
    Done, with whatever was settled.

    What you never get to and said nothing about was passed over.
    """

    command = "reviews.finish"
    review_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        review = await _end(session, self.review_id, ReviewState.DONE)
        for each in await read_loose_ends(session, review):
            if each.about is About.NEVER and each.answer is None:
                await PassOver(item_id=each.item.id).apply(session)
        return Done(f"The weekly review for the week of {review.week.isoformat()} is done", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.reviews.examples import example_review  # noqa: PLC0415 - examples open a review

        return cls(review_id=(await example_review(session)).review_id)


class SkipReview(Command[None]):
    """No review for that week. The next one comes at its own time."""

    command = "reviews.skip"
    review_id: UUID
    # The card's own answer closes it
    from_card: bool = False

    async def apply(self, session: AsyncSession) -> Done[None]:
        review = await _end(session, self.review_id, ReviewState.SKIPPED, with_card=not self.from_card)
        return Done(f"Skipped the weekly review for the week of {review.week.isoformat()}", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(review_id=(await FinishReview.example(session)).review_id)
