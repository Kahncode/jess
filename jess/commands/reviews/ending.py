"""A review ends: done, or skipped for that time. Its card goes with it, and both are undone together."""

from typing import Self
from uuid import UUID

from sqlalchemy import func, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Command, Done
from jess.commands.reviews.asking import About
from jess.commands.reviews.card import close_card
from jess.commands.reviews.kinds import ReviewKind, said
from jess.commands.reviews.loose_ends import read_loose_ends
from jess.commands.reviews.rows import ReviewState, get_open
from jess.commands.slow_burn.commands import PassOver
from jess.db.review_models import Review


async def _end(session: AsyncSession, review_id: UUID, state: ReviewState, *, with_card: bool = True) -> Review:
    review = await get_open(session, review_id)
    ended = update(Review).where(Review.id == review.id)
    await session.execute(ended.values(state=state, ended_at=func.now()))
    if with_card:
        await close_card(session, review)
    return review


class FinishReview(Command[None]):
    """
    Done, with whatever was settled.

    The goals whose year is over end with a goals review, each as it went. In a weekly one, what you never get to and said nothing about was passed over.
    """

    command = "reviews.finish"
    review_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        review = await get_open(session, self.review_id)
        if review.kind == ReviewKind.GOALS:
            from jess.commands.reviews.goals.closing import end_the_year  # noqa: PLC0415 - which reads reviews

            await end_the_year(session, review)
        # As you saw them while it was open
        asked = await read_loose_ends(session, review)
        await _end(session, self.review_id, ReviewState.DONE)
        for each in asked:
            if each.about is About.NEVER and each.answer is None:
                await PassOver(item_id=each.item.id).apply(session)
        return Done(f"The {said(review)} is done", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.reviews.examples import example_review  # noqa: PLC0415 - examples open a review

        return cls(review_id=(await example_review(session)).review_id)


class SkipReview(Command[None]):
    """No review this time. The next one comes at its own time."""

    command = "reviews.skip"
    review_id: UUID
    # The card's own answer closes it
    from_card: bool = False

    async def apply(self, session: AsyncSession) -> Done[None]:
        review = await _end(session, self.review_id, ReviewState.SKIPPED, with_card=not self.from_card)
        return Done(f"Skipped the {said(review)}", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(review_id=(await FinishReview.example(session)).review_id)
