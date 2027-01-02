"""
The quarters a goals review is between, and how the goals in them went (D208): by code, and your word over it.

It plans the nearest quarter still ahead of the day it is for, and looks back on the one before. A goal for the year is
one whose time box is a year, and an objective of a quarter one whose time box is that quarter.
"""

from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum
from typing import Self
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.goals.standing import Going
from jess.commands.goals.views import GoalNumber, Goals, GoalView
from jess.commands.goals.work import GOALS
from jess.commands.items.common import OPEN_STATUSES, ItemRef, Status
from jess.commands.items.time_boxes import is_quarter, is_year, last_day, nearest_quarter, quarter_of
from jess.db.review_models import Review, ReviewGoal

_DAY = timedelta(days=1)
# Of the tasks for an objective, how many are named
_NAMED = 10
_LAST_START = 10


class HowItWent(StrEnum):
    """Stored: never rename one."""

    REACHED = "reached"
    PARTLY_REACHED = "partly_reached"
    NOT_REACHED = "not_reached"


@dataclass(frozen=True)
class Quarters:
    """Each by its first day: the one looked back on, and the one planned."""

    last: date
    planned: date

    @classmethod
    def of(cls, day: date) -> Self:
        planned = nearest_quarter(day)
        return cls(quarter_of(planned - _DAY), planned)

    @property
    def ended_on(self) -> date:
        return last_day(self.last)

    @property
    def closes_the_year(self) -> bool:
        return self.last.month == _LAST_START


class YearGoal(BaseModel):
    goal: GoalView
    # Its year is over with this quarter: it ends in this review, as you say or as it went
    is_over: bool
    # Your word if you gave it, else what was found
    how: HowItWent
    found: HowItWent


class QuarterGoal(BaseModel):
    """An objective of the last quarter."""

    goal: GoalView
    # The goals for the year it is for
    serves: list[ItemRef]
    # Of one that moved to the next quarter, as it was then
    how: HowItWent
    found: HowItWent
    # What shows it, beside its number and its key results: the tasks for it done in the quarter, and those left
    done: list[ItemRef]
    left: list[ItemRef]


def yearly(goals: Goals) -> list[UUID]:
    """Every goal for a year still to reach, the oldest first."""
    return [each for each in _years(goals) if goals.items[each].status in OPEN_STATUSES]


def _years(goals: Goals) -> list[UUID]:
    return [
        each
        for each, item in goals.items.items()
        if item.preset in GOALS and item.state == "active" and is_year(item.time_box_start, item.time_box_end)
    ]


def objectives_of(goals: Goals, quarter: date) -> list[UUID]:
    """Those whose time box is that quarter, give or take some days. The oldest first."""
    found = []
    for each, item in goals.items.items():
        start, end = item.time_box_start, item.time_box_end
        if item.preset in GOALS and item.state == "active" and is_quarter(start, end) and start and end:
            middle = start + (end - start) / 2
            if quarter_of(middle) == quarter:
                found.append(each)
    return found


def looked_back_on(goals: Goals, quarters: Quarters, said: dict[UUID, HowItWent]) -> list[UUID]:
    """The objectives of the last quarter, with those the review has a word on that moved to another since."""
    there = set(objectives_of(goals, quarters.last)) | (said.keys() - set(_years(goals)))
    return [
        each for each, item in goals.items.items() if each in there and item.preset in GOALS and item.state == "active"
    ]


def served_years(goals: Goals, item_id: UUID) -> list[ItemRef]:
    """The goals for the year it is for, still to reach."""
    years = [each for each in yearly(goals) if item_id in goals.served.all_for(each)]
    return [ItemRef(id=each, title=goals.items[each].title) for each in years]


def over(goals: Goals, quarters: Quarters) -> list[UUID]:
    """Those still to end whose year is over by the end of the last quarter."""

    def is_over(item_id: UUID) -> bool:
        end = goals.items[item_id].time_box_end
        return end is not None and end <= quarters.ended_on

    return [each for each in yearly(goals) if is_over(each)]


def _has_moved(number: GoalNumber) -> bool:
    if number.status == Status.DONE or number.going is Going.REACHED:
        return True
    if number.value is None or number.start is None:
        return False
    return (number.value - number.start) * (number.target - number.start) > 0


def how_it_went(view: GoalView) -> HowItWent:
    """
    Reached: you ticked it, or its number met its target. Partly: it went some of the way.

    An objective without a number of its own is as its key results are.
    """
    if view.status == Status.DONE:
        return HowItWent.REACHED
    parts = view.key_results if view.measure is None else []
    if parts:
        met = all(each.going is Going.REACHED or each.status == Status.DONE for each in parts)
    else:
        met = view.going is Going.REACHED
    if met:
        return HowItWent.REACHED
    return HowItWent.PARTLY_REACHED if any(map(_has_moved, (view, *parts))) else HowItWent.NOT_REACHED


async def read_said(session: AsyncSession, review: Review) -> dict[UUID, HowItWent]:
    query = select(ReviewGoal.item_id, ReviewGoal.said).where(ReviewGoal.review_id == review.id)
    return {item_id: HowItWent(said) for item_id, said in await session.execute(query) if said is not None}


def year_goals(goals: Goals, quarters: Quarters, said: dict[UUID, HowItWent]) -> list[YearGoal]:
    """Those of the year of the last quarter, and any of an earlier one that never ended."""
    still, found = set(over(goals, quarters)), []
    for each in _years(goals):
        item = goals.items[each]
        assert item.time_box_start is not None  # noqa: S101 - it has a time box
        assert item.time_box_end is not None  # noqa: S101 - as above
        in_it = item.time_box_start <= quarters.ended_on and item.time_box_end >= quarters.last
        if in_it or each in still:
            view = goals.view(each)
            went = how_it_went(view)
            is_over = item.time_box_end <= quarters.ended_on
            found.append(YearGoal(goal=view, is_over=is_over, how=said.get(each, went), found=went))
    return found


def next_year_goals(goals: Goals, quarters: Quarters) -> list[GoalView]:
    """Those that begin with the quarter planned, or later."""
    ids = [each for each in yearly(goals) if (goals.items[each].time_box_start or date.min) > quarters.ended_on]
    return [goals.view(each) for each in ids]


def quarter_goals(goals: Goals, quarters: Quarters, said: dict[UUID, HowItWent]) -> list[QuarterGoal]:
    return [_quarter_goal(goals, each, quarters, said.get(each)) for each in looked_back_on(goals, quarters, said)]


def _quarter_goal(goals: Goals, item_id: UUID, quarters: Quarters, said: HowItWent | None) -> QuarterGoal:
    view, rows = goals.view(item_id), goals.served.tree.rows
    went = how_it_went(view)
    tasks = [rows[each] for each in sorted(goals.served.tasks_for(item_id))]
    done = [each for each in tasks if each.status == Status.DONE]
    done = [each for each in done if each.done_at and each.done_at.astimezone(goals.zone).date() >= quarters.last]
    left = [each for each in tasks if each.status in OPEN_STATUSES]
    return QuarterGoal(
        goal=view,
        serves=served_years(goals, item_id),
        how=said or went,
        found=went,
        done=[ItemRef(id=each.id, title=each.title) for each in done[:_NAMED]],
        left=[ItemRef(id=each.id, title=each.title) for each in left[:_NAMED]],
    )
