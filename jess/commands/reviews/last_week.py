"""
Last week's objectives: each done, partly done or not touched, by code, with what shows it, and your word on it.

Done is what was ticked, partly done what someone worked on. A time in your calendar was a plan: it is told as one, and
never makes anything done.
"""

from collections import defaultdict
from collections.abc import Sequence
from datetime import date, datetime
from enum import StrEnum
from typing import Self
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.calendars.days import starts
from jess.commands.items.change import ChangeItem
from jess.commands.items.common import OPEN_STATUSES, ItemRef, Status, get_item, quoted
from jess.commands.items.lifecycle import Complete
from jess.commands.items.lists import ItemSummary
from jess.commands.layer import Actor, Command, Done
from jess.commands.objectives.commands import NotChosenError
from jess.commands.objectives.views import Objective, ObjectiveState, PlannedTime, read_week
from jess.commands.objectives.weeks import WEEK, same_week
from jess.commands.reviews.kinds import ReviewKind
from jess.commands.reviews.rows import get_open
from jess.commands.zones import zone_or_utc
from jess.db.item_models import Item, ItemEvent
from jess.db.passed_models import PassedTime
from jess.db.planning_models import WeekObjective
from jess.db.series_models import Occurrence, Series

# Of the tasks under one, how many are named
_NAMED = 10


class How(StrEnum):
    """Stored: never rename one."""

    DONE = "done"
    PARTLY_DONE = "partly_done"
    NOT_TOUCHED = "not_touched"


class LastWeekObjective(BaseModel):
    item: ItemSummary
    parent: ItemRef | None
    weeks_chosen: int
    # Your word if you gave it, else what was found
    how: How
    found: How
    # What shows it: the tasks under it done that week and those left, how often it was done if it repeats, and when you
    # last started it or wrote on it
    done: list[ItemRef]
    left: list[ItemRef]
    times_done: int
    worked_on: datetime | None
    # The times it had. Only a plan
    planned: list[PlannedTime]


async def read_last_week(session: AsyncSession, week: date) -> list[LastWeekObjective]:
    """The objectives of the week before the one planned, in the order they were chosen."""
    before = await read_week(session, week - WEEK)
    ids = [each.item.id for each in before.objectives]
    if not ids:
        return []
    begins = starts(before.week, await zone_or_utc(session))
    chosen = select(WeekObjective.item_id, WeekObjective.said).where(same_week(before.week))
    said = {item_id: How(word) for item_id, word in await session.execute(chosen) if word is not None}
    under, times, worked, passed = (
        await _under(session, ids, begins),
        await _times_done(session, ids, begins),
        await _worked_on(session, ids, begins),
        await _passed(session, ids, before.week),
    )
    return [
        _scored(
            each,
            said.get(each.item.id),
            tasks=under[each.item.id],
            times=times.get(each.item.id, 0),
            worked=worked,
            passed=passed,
        )
        for each in before.objectives
    ]


type _Tasks = tuple[list[ItemRef], list[ItemRef]]


def _scored(  # noqa: PLR0913 - what shows it
    objective: Objective,
    said: How | None,
    *,
    tasks: _Tasks,
    times: int,
    worked: dict[UUID, datetime],
    passed: dict[UUID, list[PlannedTime]],
) -> LastWeekObjective:
    (done, left), item_id = tasks, objective.item.id
    found = How.NOT_TOUCHED
    if objective.state is ObjectiveState.DONE:
        found = How.DONE
    elif done or times or item_id in worked:
        found = How.PARTLY_DONE
    planned = {(each.item_id, each.starts_at, each.on_date): each for each in passed.get(item_id, [])}
    planned |= {(each.item_id, each.starts_at, each.on_date): each for each in objective.planned}
    return LastWeekObjective(
        item=objective.item,
        parent=objective.parent,
        weeks_chosen=objective.weeks_chosen,
        how=said or found,
        found=found,
        done=done[:_NAMED],
        left=left[:_NAMED],
        times_done=times,
        worked_on=worked.get(item_id),
        planned=list(planned.values()),
    )


def _tree(ids: Sequence[UUID]):  # noqa: ANN202 - a recursive query's columns
    tree = select(Item.id.label("root"), Item.id).where(Item.id.in_(ids)).cte("tree", recursive=True)
    child = aliased(Item)
    return tree.union_all(select(tree.c.root, child.id).where(child.parent_id == tree.c.id))


async def _under(session: AsyncSession, ids: Sequence[UUID], begins: datetime) -> dict[UUID, _Tasks]:
    """The tasks under each, those with nothing under them: done since the week began, and still open."""
    tree, child = _tree(ids), aliased(Item)
    leaf = ~select(child.id).where(child.parent_id == Item.id, child.status != Status.DROPPED).exists()
    query = (
        select(tree.c.root, Item.id, Item.title, Item.status)
        .join(Item, Item.id == tree.c.id)
        .where(tree.c.root != Item.id, leaf)
        .where(or_(and_(Item.status == Status.DONE, Item.done_at >= begins), Item.status.in_(OPEN_STATUSES)))
        .order_by(Item.id)
    )
    found: dict[UUID, _Tasks] = defaultdict(lambda: ([], []))
    for root, item_id, title, status in await session.execute(query):
        found[root][0 if status == Status.DONE else 1].append(ItemRef(id=item_id, title=title))
    return found


async def _times_done(session: AsyncSession, ids: Sequence[UUID], begins: datetime) -> dict[UUID, int]:
    query = (
        select(Series.item_id, func.count())
        .join(Occurrence, Occurrence.series_id == Series.id)
        .where(Series.item_id.in_(ids), Occurrence.done_at >= begins)
        .group_by(Series.item_id)
    )
    return dict((await session.execute(query)).all())


async def _worked_on(session: AsyncSession, ids: Sequence[UUID], begins: datetime) -> dict[UUID, datetime]:
    """When you last started it, or anything under it, or wrote on it."""
    tree, log = _tree(ids), ItemEvent
    yours = and_(log.actor == Actor.YOU, or_(log.kind != "status", log.to_status == Status.IN_PROGRESS))
    query = (
        select(tree.c.root, func.max(log.created_at))
        .join(log, log.item_id == tree.c.id)
        .where(yours, log.created_at >= begins)
        .group_by(tree.c.root)
    )
    return dict((await session.execute(query)).all())


async def _passed(session: AsyncSession, ids: Sequence[UUID], week: date) -> dict[UUID, list[PlannedTime]]:
    """The times it had in the week and wasn't done in, even when it was planned again since."""
    tree, row = _tree(ids), PassedTime
    query = (
        select(tree.c.root, row.item_id, row.starts_at, row.ends_at)
        .join(row, row.item_id == tree.c.id)
        .where(row.day >= week, row.day < week + WEEK)
        .order_by(row.starts_at)
    )
    found: dict[UUID, list[PlannedTime]] = defaultdict(list)
    for root, item_id, starts_at, ends_at in await session.execute(query):
        found[root].append(PlannedTime(item_id=item_id, starts_at=starts_at, ends_at=ends_at, on_date=None))
    return found


_WORDS = {How.DONE: "done", How.PARTLY_DONE: "partly done", How.NOT_TOUCHED: "not touched"}


class CorrectLastWeek(Command[None]):
    """
    What you say came of one of last week's objectives.

    A task you say is done is finished, and one you say isn't is open again. One with open tasks under it, or that
    repeats, only has your word: what is left of it stays as it is.
    """

    command = "reviews.correct"
    review_id: UUID
    item_id: UUID
    how: How

    async def apply(self, session: AsyncSession) -> Done[None]:
        review, item = await get_open(session, self.review_id, ReviewKind.WEEKLY), await get_item(session, self.item_id)
        chosen = update(WeekObjective).where(WeekObjective.item_id == item.id, same_week(review.week - WEEK))
        if (await session.execute(chosen.values(said=self.how).returning(WeekObjective.id))).first() is None:
            raise NotChosenError(item.title)
        if self.how is How.DONE and item.status in OPEN_STATUSES and not await has_more(session, item.id):
            await Complete(item_id=item.id).apply(session)
        elif self.how is not How.DONE and item.status == Status.DONE:
            back = Status.IN_PROGRESS if self.how is How.PARTLY_DONE else Status.NOT_STARTED
            await ChangeItem(item_id=item.id, status=back).apply(session)
        return Done(f"{quoted(item.title)}, last week: {_WORDS[self.how]}", None, space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.reviews.examples import example_review  # noqa: PLC0415 - examples open a review

        found = await example_review(session)
        return cls(review_id=found.review_id, item_id=found.objective, how=How.DONE)


async def has_more(session: AsyncSession, item_id: UUID) -> bool:
    """Something open under it, or a time it repeats at."""
    under = select(Item.id).where(Item.parent_id == item_id, Item.status.in_(OPEN_STATUSES))
    repeats = select(Series.id).where(Series.item_id == item_id, Series.stopped_at.is_(None))
    return bool((await session.execute(select(or_(under.exists(), repeats.exists())))).scalar_one())
