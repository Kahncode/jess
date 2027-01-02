"""The review as the app shows it: its parts in their order, where you stopped, and all that is in it."""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.goals.views import GoalView
from jess.commands.objectives.weeks import WEEK
from jess.commands.reviews.kinds import ReviewKind
from jess.commands.reviews.last_week import LastWeekObjective, read_last_week
from jess.commands.reviews.loose_ends import QuestionView, read_loose_ends
from jess.commands.reviews.next_week import NextWeek, read_next_week
from jess.commands.reviews.other_goals import read_other_goals
from jess.commands.reviews.parts import at_part
from jess.commands.reviews.planning import ReviewPlan, read_review_plan
from jess.commands.reviews.rows import ReviewState, get_review, off_in
from jess.commands.routines.read import ShownPart, routine_run
from jess.commands.series import clock
from jess.db.review_models import Review


class WeeklyReviewView(BaseModel):
    id: UUID
    state: ReviewState
    # The first day of the week it plans, and of the week it looks back on
    week: date
    last_week: date
    opened_at: datetime
    ended_at: datetime | None
    # The run its parts are of: a part of your own opens its chat with it
    run_id: UUID
    # In their order. A built-in one has its `kind`, and what it shows now is below
    parts: list[ShownPart]
    # The part you stopped at. None: you didn't start
    at_part_id: UUID | None
    objectives: list[LastWeekObjective]
    # Your goals it is time to look at, but for those of the goals review, each with what is in it
    goals: list[GoalView]
    loose_ends: list[QuestionView]
    next_week: NextWeek
    plan: ReviewPlan


async def read_review(session: AsyncSession, review: Review) -> WeeklyReviewView:
    now, off = clock.now(), await off_in(session, review)
    return WeeklyReviewView(
        id=review.id,
        state=ReviewState(review.state),
        week=review.week,
        last_week=review.week - WEEK,
        opened_at=review.created_at,
        ended_at=review.ended_at,
        run_id=review.run_id,
        parts=(await routine_run(session, review.run_id)).parts,
        at_part_id=await at_part(session, review),
        objectives=[each for each in await read_last_week(session, review.week) if each.item.space_id not in off],
        goals=await read_other_goals(session, review),
        loose_ends=await read_loose_ends(session, review),
        next_week=await read_next_week(session, review, now),
        plan=await read_review_plan(session, review, now),
    )


async def read_one(session: AsyncSession, review_id: UUID) -> WeeklyReviewView:
    return await read_review(session, await get_review(session, review_id, ReviewKind.WEEKLY))
