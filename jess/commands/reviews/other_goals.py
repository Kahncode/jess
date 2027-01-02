"""
Your other goals, in the weekly review (D208): all but those of the goals review, each at its own `review_rhythm`.

Every week unless you say otherwise. Which ones a review goes through is settled as it opens; one you skip doesn't count.
"""

import uuid

from sqlalchemy import func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.goals.views import Goals, GoalView, read_all
from jess.commands.items.common import ReviewRhythm
from jess.commands.items.time_boxes import is_quarter
from jess.commands.reviews.goals.quarters import yearly
from jess.commands.reviews.kinds import ReviewKind
from jess.commands.reviews.numbers import is_asked_about, is_time
from jess.commands.reviews.rows import ReviewState, off_in
from jess.db.review_models import Review, ReviewGoal
from jess.db.user import require_user


def other_goals(goals: Goals) -> list[uuid.UUID]:
    """Those in no other goal. An objective for a quarter is the goals review's too, while there is one."""
    inside = {each for goal in goals.items for each in goals.served.tree.under.get(goal, ())}
    years = yearly(goals)

    def is_other(item_id: uuid.UUID) -> bool:
        item = goals.items[item_id]
        if item_id in inside or item_id in years or not is_asked_about(goals, item_id):
            return False
        return not (years and is_quarter(item.time_box_start, item.time_box_end))

    return [each for each in goals.items if is_other(each)]


async def due_goals(session: AsyncSession, review: Review) -> list[uuid.UUID]:
    """What a review that opens now goes through."""
    goals, row, off = await read_all(session), ReviewGoal, await off_in(session, review)
    query = select(row.item_id, func.max(Review.for_day)).join(Review, Review.id == row.review_id)
    query = query.where(Review.kind == ReviewKind.WEEKLY, Review.state == ReviewState.DONE).group_by(row.item_id)
    last = dict((await session.execute(query)).all())

    def rhythm(item_id: uuid.UUID) -> ReviewRhythm:
        return ReviewRhythm(goals.items[item_id].review_rhythm or ReviewRhythm.WEEKLY)

    others = [each for each in other_goals(goals) if goals.items[each].space_id not in off]
    return [each for each in others if is_time(rhythm(each), last.get(each), review.week)]


async def go_through(session: AsyncSession, review: Review) -> None:
    """In the command that opens the review."""
    ids = {"user_id": await require_user(session), "review_id": review.id}
    rows = [{"id": uuid.uuid7(), "item_id": each} | ids for each in await due_goals(session, review)]
    if rows:
        await session.execute(insert(ReviewGoal), rows)


async def read_other_goals(session: AsyncSession, review: Review) -> list[GoalView]:
    query = select(ReviewGoal.item_id).where(ReviewGoal.review_id == review.id).order_by(ReviewGoal.id)
    ids = (await session.execute(query)).scalars().all()
    if not ids:
        return []
    goals, off = await read_all(session), await off_in(session, review)
    return [goals.view(each) for each in ids if each in goals.items and goals.items[each].space_id not in off]
