"""
Plan my week (features §7, §10): the planner, asked for the week the review plans, and what came of it.

Only that week and those after it change: what is planned before stays. What it wrote is undone at once, as any replan.
"""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.planning.result import DidNotFit
from jess.commands.planning.runs import PlanRunKind, PlanRunView, find_run
from jess.commands.planning.sources import read_titles
from jess.commands.planning.starting import replan_in_run, start_replan
from jess.commands.planning.view import still_left
from jess.commands.reviews.kinds import ReviewKind
from jess.commands.reviews.rows import get_open
from jess.db.planning_models import PlanRun
from jess.db.review_models import Review


class ReviewPlan(BaseModel):
    # The last one asked for that week, under way included. None: you didn't ask yet
    run: PlanRunView | None
    # What didn't fit and still has no way out taken, with its ways out
    did_not_fit: list[DidNotFit]
    # The titles of what those wait for, by id
    titles: dict[UUID, str]


async def read_review_plan(session: AsyncSession, review: Review, now: datetime) -> ReviewPlan:
    asked = select(PlanRun).where(PlanRun.kind == PlanRunKind.REPLAN, PlanRun.week == review.week)
    asked = asked.where(PlanRun.status != "interrupted", PlanRun.created_at >= review.created_at)
    run = await find_run(session, asked.order_by(PlanRun.id.desc()).limit(1))
    left = [] if run is None or run.result is None or run.undone else await still_left(session, run.result, now)
    titles = await read_titles(session, {each for out in left for each in out.waits_for})
    return ReviewPlan(run=run, did_not_fit=left, titles=titles)


async def plan_the_week(session: AsyncSession, review_id: UUID) -> PlanRunView:
    """As a job, from the app."""
    review = await get_open(session, review_id, ReviewKind.WEEKLY)
    return await start_replan(session, review.week)


async def plan_in_run(session: AsyncSession, review_id: UUID, run_id: UUID) -> UUID:
    """For a chat, which carries it out itself. The plan to carry out."""
    review = await get_open(session, review_id, ReviewKind.WEEKLY)
    return await replan_in_run(session, run_id, review.week)
