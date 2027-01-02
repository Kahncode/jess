"""A review for the commands' examples: last week's objective, a project with nothing left to do, and its card."""

import uuid
from dataclasses import dataclass
from datetime import date
from uuid import UUID

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import Preset
from jess.commands.items.create import example_item
from jess.commands.layer import Actor, execute
from jess.commands.objectives.commands import ChooseForWeek
from jess.commands.objectives.weeks import WEEK
from jess.commands.reviews.kinds import ReviewKind
from jess.commands.reviews.opening import OpenReview
from jess.db.review_models import ReviewQuestion
from jess.db.time_models import Run
from jess.db.user import require_user

EXAMPLE_WEEK = date(2027, 1, 11)


@dataclass(frozen=True)
class ExampleReview:
    review_id: UUID
    # Chosen for the week before
    objective: UUID
    # It has no next step, which is asked in `question`
    project: UUID
    question: UUID


async def example_run(session: AsyncSession) -> UUID:
    """A run that ended: runs are history, which no command writes."""
    run_id, user_id = uuid.uuid7(), await require_user(session)
    values = {"kind": "model", "trigger": "background", "status": "interrupted"}
    await session.execute(insert(Run).values(id=run_id, user_id=user_id, **values))
    return run_id


async def example_review(session: AsyncSession) -> ExampleReview:
    objective = await example_item(session, "Write the quote")
    project = await example_item(session, "Workshop", preset=Preset.PROJECT)
    choose = ChooseForWeek(item_ids=(objective.id,), week=EXAMPLE_WEEK - WEEK)
    await execute(session, choose, actor=Actor.YOU)
    opened = OpenReview(kind=ReviewKind.WEEKLY, for_day=EXAMPLE_WEEK, run_id=await example_run(session))
    review_id = (await execute(session, opened, actor=Actor.JESS)).value
    row = ReviewQuestion
    question = select(row.id).where(row.review_id == review_id, row.item_id == project.id)
    return ExampleReview(review_id, objective.id, project.id, (await session.execute(question)).scalar_one())
