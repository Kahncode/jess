"""The review as the app shows it: its parts in their order, where you stopped, and all that is in it."""

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import NotFoundError
from jess.commands.objectives.weeks import WEEK
from jess.commands.reviews.last_week import LastWeekObjective, read_last_week
from jess.commands.reviews.loose_ends import QuestionView, read_loose_ends
from jess.commands.reviews.next_week import NextWeek, read_next_week
from jess.commands.reviews.planning import ReviewPlan, read_review_plan
from jess.commands.reviews.rows import ReviewState, get_open, get_review
from jess.commands.routines.read import ShownPart, routine_run
from jess.commands.series import clock
from jess.db.review_models import WeeklyReview
from jess.db.routine_models import RoutineRun, RoutineRunPart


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
    loose_ends: list[QuestionView]
    next_week: NextWeek
    plan: ReviewPlan


class PartNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("The review has no such part")


async def read_review(session: AsyncSession, review: WeeklyReview) -> WeeklyReviewView:
    now, at = clock.now(), select(RoutineRun.at_part_id).where(RoutineRun.run_id == review.run_id)
    return WeeklyReviewView(
        id=review.id,
        state=ReviewState(review.state),
        week=review.week,
        last_week=review.week - WEEK,
        opened_at=review.created_at,
        ended_at=review.ended_at,
        run_id=review.run_id,
        parts=(await routine_run(session, review.run_id)).parts,
        at_part_id=(await session.execute(at)).scalar_one(),
        objectives=await read_last_week(session, review.week),
        loose_ends=await read_loose_ends(session, review),
        next_week=await read_next_week(session, review, now),
        plan=await read_review_plan(session, review, now),
    )


async def read_one(session: AsyncSession, review_id: UUID) -> WeeklyReviewView:
    return await read_review(session, await get_review(session, review_id))


async def stop_at(session: AsyncSession, review_id: UUID, part_id: UUID) -> None:
    """Where you are in it, for any device. Kept with its run, which is history: no change of yours, and no undo."""
    review = await get_open(session, review_id)
    of_run = select(RoutineRunPart.id).where(RoutineRunPart.id == part_id, RoutineRunPart.run_id == review.run_id)
    if (await session.execute(of_run)).scalar_one_or_none() is None:
        raise PartNotFoundError
    await session.execute(update(RoutineRun).where(RoutineRun.run_id == review.run_id).values(at_part_id=part_id))
