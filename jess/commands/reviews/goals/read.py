"""The goals review as the app shows it: its parts in their order, where you stopped, and all that is in it."""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.goals.views import GoalView, read_all
from jess.commands.reviews.goals.keeping import read_next_quarter
from jess.commands.reviews.goals.next_quarter import NextQuarter
from jess.commands.reviews.goals.quarters import (
    QuarterGoal,
    Quarters,
    YearGoal,
    next_year_goals,
    quarter_goals,
    read_said,
    year_goals,
)
from jess.commands.reviews.kinds import ReviewKind
from jess.commands.reviews.loose_ends import QuestionView, read_loose_ends
from jess.commands.reviews.parts import at_part
from jess.commands.reviews.rows import ReviewState, get_review, off_in
from jess.commands.routines.read import ShownPart, routine_run
from jess.db.review_models import Review


class GoalsReviewView(BaseModel):
    id: UUID
    state: ReviewState
    # The quarter it plans and the one it looks back on, each by its first day
    quarter: date
    last_quarter: date
    # The last of its year: the goals of the next are set in it
    closes_the_year: bool
    opened_at: datetime
    ended_at: datetime | None
    # The run its parts are of: a part of your own opens its chat with it
    run_id: UUID
    # In their order. A built-in one has its `kind`, and what it shows now is below
    parts: list[ShownPart]
    # The part you stopped at. None: you didn't start
    at_part_id: UUID | None
    year: list[YearGoal]
    # Those set for the year after
    next_year: list[GoalView]
    objectives: list[QuarterGoal]
    stalled: list[QuestionView]
    next_quarter: NextQuarter


async def read_goals_review(session: AsyncSession, review: Review) -> GoalsReviewView:
    goals, quarters, said = await read_all(session), Quarters.of(review.for_day), await read_said(session, review)
    off = await off_in(session, review)

    def is_on(goal: GoalView) -> bool:
        return goals.items[goal.id].space_id not in off

    return GoalsReviewView(
        id=review.id,
        state=ReviewState(review.state),
        quarter=quarters.planned,
        last_quarter=quarters.last,
        closes_the_year=quarters.closes_the_year,
        opened_at=review.created_at,
        ended_at=review.ended_at,
        run_id=review.run_id,
        parts=(await routine_run(session, review.run_id)).parts,
        at_part_id=await at_part(session, review),
        year=[each for each in year_goals(goals, quarters, said) if is_on(each.goal)],
        next_year=[each for each in next_year_goals(goals, quarters) if is_on(each)],
        objectives=[each for each in quarter_goals(goals, quarters, said) if is_on(each.goal)],
        stalled=await read_loose_ends(session, review),
        next_quarter=await read_next_quarter(session, goals, review),
    )


async def read_one_goals_review(session: AsyncSession, review_id: UUID) -> GoalsReviewView:
    return await read_goals_review(session, await get_review(session, review_id, ReviewKind.GOALS))
