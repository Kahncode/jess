"""A goals review for the commands' examples, the last of its year, with a goal that ends and one that goes on."""

from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.goals.measuring import SetMeasure
from jess.commands.items.common import Preset
from jess.commands.items.create import example_item
from jess.commands.items.links import Link, LinkKind
from jess.commands.layer import Actor, execute
from jess.commands.reviews.examples import example_run
from jess.commands.reviews.kinds import ReviewKind
from jess.commands.reviews.opening import OpenReview


@dataclass(frozen=True)
class ExampleGoalsReview:
    review_id: UUID
    # Its year is over, with a task in it
    year: UUID
    # For the next one, with a number: an objective is suggested for it
    ahead: UUID
    # Of the last quarter, and not reached
    objective: UUID


def _box(start: date, end: date) -> dict[str, Any]:
    return {"time_box_start": start, "time_box_end": end}


async def example_goals_review(session: AsyncSession) -> ExampleGoalsReview:
    this, after = _box(date(2026, 1, 1), date(2026, 12, 31)), _box(date(2027, 1, 1), date(2027, 12, 31))
    year = await example_item(session, "Run a half marathon", preset=Preset.GOAL, **this)
    await example_item(session, "Find a race", parent_id=year.id)
    ahead = await example_item(session, "Save for the roof", preset=Preset.GOAL, **after)
    saved = {"name": "Saved", "unit": "€", "start": 0, "target": 8000, "method": "asked", "asked_every": "monthly"}
    await execute(session, SetMeasure.model_validate({"item_id": ahead.id} | saved), actor=Actor.YOU)
    quarter = _box(date(2026, 10, 1), date(2026, 12, 31))
    objective = await example_item(session, "Run 15 km", preset=Preset.OBJECTIVE, **quarter)
    link = Link(kind=LinkKind.SERVES, from_item_id=objective.id, to_item_id=year.id)
    await execute(session, link, actor=Actor.YOU)
    opened = OpenReview(kind=ReviewKind.GOALS, for_day=date(2026, 12, 28), run_id=await example_run(session))
    review_id = (await execute(session, opened, actor=Actor.JESS)).value
    return ExampleGoalsReview(review_id, year.id, ahead.id, objective.id)
