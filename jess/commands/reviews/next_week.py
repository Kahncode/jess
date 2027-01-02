"""
Next week's objectives (features §7, §10): what Jess suggests, and what you keep.

Those not done come first, then what you just said is for next week, what is due, and the next steps of your goals, those
behind first, and of your projects. Nothing is chosen until you keep it. What you take out isn't suggested at the next review,
nor is what is about a space that is off, while it is.
"""

import uuid
from collections.abc import Iterable, Iterator
from datetime import date, datetime, timedelta
from enum import StrEnum
from typing import Self
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import delete, insert, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.goals.views import Goals, read_all
from jess.commands.goals.work import GOALS
from jess.commands.items.common import OPEN_STATUSES, ItemRef, Owner, Preset, Status
from jess.commands.items.lists import ItemSummary, listed, summaries
from jess.commands.items.next_step import Tree, read_tree
from jess.commands.layer import Command, Done
from jess.commands.objectives.commands import SuggestedIds, choose, dismiss, open_items
from jess.commands.objectives.views import Chosen, Objective, read_week
from jess.commands.objectives.weeks import WEEK, same_week
from jess.commands.planning.days import read_days
from jess.commands.reviews.kinds import ReviewKind
from jess.commands.reviews.last_week import How, read_last_week
from jess.commands.reviews.loose_ends import taken_on
from jess.commands.reviews.rows import get_open, off_in, previous
from jess.db.item_models import Item, ItemLink
from jess.db.planning_models import WeekObjective
from jess.db.review_models import Review, ReviewLeftOut
from jess.db.series_models import Series
from jess.db.user import require_user

# Beside those not done, which all come back
_MOST_NEW = 10
_DAY = timedelta(days=1)


class WhySuggested(StrEnum):
    NOT_DONE = "not_done"
    YOU_SAID = "you_said"
    DUE = "due"
    GOAL = "goal"
    PROJECT = "project"


class Suggested(BaseModel):
    item: ItemSummary
    parent: ItemRef | None
    why: WhySuggested
    # How many weeks it was chosen for: 0 for one that is new
    weeks_chosen: int
    # What is left of it, in minutes. None: it has no length
    left_min: int | None


class NextWeek(BaseModel):
    # Its first day
    week: date
    # Those you kept
    objectives: list[Objective]
    suggestions: list[Suggested]
    # What is left of those kept, and of those suggested, for those with a length
    kept_min: int
    suggested_min: int
    # The time your windows have left that week. None: your calendars can't be read, or you have no window
    free_min: int | None


async def read_next_week(session: AsyncSession, review: Review, now: datetime) -> NextWeek:
    chosen = await read_week(session, review.week)
    kept = {each.item.id for each in chosen.objectives}
    suggestions = await _suggestions(session, review, chosen.suggestions, kept)
    days = await read_days(session, chosen.week, chosen.week + 6 * _DAY, now)
    free = [each.spare_minutes for each in days if each.spare_minutes is not None]
    left = [left_of(each.item) for each in chosen.objectives if each.state != "done"]
    return NextWeek(
        week=chosen.week,
        objectives=chosen.objectives,
        suggestions=suggestions,
        kept_min=sum(each or 0 for each in left),
        suggested_min=sum(each.left_min or 0 for each in suggestions),
        free_min=sum(free) if free else None,
    )


def left_of(item: ItemSummary) -> int | None:
    """What its open tasks add up to, or its own length."""
    if item.progress is not None and item.progress.estimate_total_min:
        return item.progress.estimate_total_min - item.progress.estimate_done_min
    return item.estimate_min


async def _left_out(session: AsyncSession, review: Review | None) -> set[UUID]:
    if review is None:
        return set()
    query = select(ReviewLeftOut.item_id).where(ReviewLeftOut.review_id == review.id)
    return set((await session.execute(query)).scalars())


async def _suggestions(
    session: AsyncSession, review: Review, carried: list[Chosen], kept: set[UUID]
) -> list[Suggested]:
    done = {each.item.id for each in await read_last_week(session, review.week) if each.how is How.DONE}
    off = await off_in(session, review)
    # One you took out is no longer carried over: that is kept on its last choice
    found = [
        Suggested(**dict(each), why=WhySuggested.NOT_DONE, left_min=left_of(each.item))
        for each in carried
        if each.item.id not in done and each.item.space_id not in off
    ]
    known = kept | done | {each.item.id for each in carried} | await _left_out(session, review)
    before = await _left_out(session, await previous(session, review.week))
    said, tree = await taken_on(session, review.id), await read_tree(session)
    new: dict[UUID, WhySuggested] = {}
    due, behind = await _due(session, review.week), _steps_behind(await read_all(session, tree=tree))
    for item_id, why in _new(tree, said, due, behind, await _goals(session)):
        if tree.rows[item_id].space_id in off:
            continue
        # What it is in stands for it, and it for what it is in
        around = {*tree.line(item_id), *tree.everything_under(item_id)}
        if not around & (known | new.keys()) and (why is WhySuggested.YOU_SAID or not around & before):
            new[item_id] = why
    return found + await _suggested(session, tree, review.week, dict(list(new.items())[:_MOST_NEW]))


def _new(
    tree: Tree, said: list[UUID], due: list[UUID], behind: Iterable[UUID], goals: set[UUID]
) -> Iterator[tuple[UUID, WhySuggested]]:
    yield from ((each, WhySuggested.YOU_SAID) for each in said if each in tree.rows and _is_open(tree, each))
    yield from ((each, WhySuggested.DUE) for each in due if each in tree.rows and _is_yours_now(tree, each))
    # Never ahead of what is due (D204)
    yield from ((each, WhySuggested.GOAL) for each in behind)
    steps = list(_steps(tree, goals))
    yield from ((each, WhySuggested.GOAL) for each, of_goal in steps if of_goal)
    yield from ((each, WhySuggested.PROJECT) for each, of_goal in steps if not of_goal)


def _is_open(tree: Tree, item_id: UUID) -> bool:
    return tree.rows[item_id].status in OPEN_STATUSES


def _is_yours_now(tree: Tree, item_id: UUID) -> bool:
    row = tree.rows[item_id]
    paused = any(tree.rows[each].jess_paused for each in tree.line(item_id))
    return _is_open(tree, item_id) and row.owner != Owner.JESS and not paused and not tree.is_held(item_id)


def _steps_behind(goals: Goals) -> Iterator[UUID]:
    """The next steps of each goal that is behind: of all that serves it or is in it, the goals in those included."""
    tree = goals.served.tree

    def yours(item_id: UUID) -> bool:
        return _is_yours_now(tree, item_id)

    for goal_id in goals.behind():
        if not yours(goal_id):
            continue
        for each in goals.served.branches(goal_id):
            if tree.is_leaf(each) and yours(each) and tree.rows[each].preset not in GOALS:
                yield each
            elif (step := tree.step(each, yours)) is not None:
                yield step.id


def _steps(tree: Tree, goals: set[UUID]) -> Iterator[tuple[UUID, bool]]:
    """The next step of each goal and project under way, and whether it is for a goal. The oldest first."""
    for item_id, row in tree.rows.items():
        if row.preset in (Preset.PROJECT, Preset.GOAL, Preset.OBJECTIVE) and _is_yours_now(tree, item_id):
            step = tree.step(item_id, lambda each: _is_yours_now(tree, each))
            if step is not None:
                yield step.id, any(each in goals for each in tree.line(item_id))


async def _due(session: AsyncSession, week: date) -> list[UUID]:
    """Due by the end of the week, or that the last plan found too little time for. The first due first."""
    query = (
        select(Item.id)
        .where(Item.status.in_(OPEN_STATUSES), Item.due.is_not(None))
        .where(or_(Item.due < week + WEEK, Item.due_at_risk))
        .order_by(Item.due, Item.id)
    )
    return list((await session.execute(query)).scalars())


async def _goals(session: AsyncSession) -> set[UUID]:
    """The goals, and what serves one."""
    serves = select(ItemLink.from_item_id).where(ItemLink.kind == "serves")
    goals = select(Item.id).where(or_(Item.preset.in_((Preset.GOAL, Preset.OBJECTIVE)), Item.id.in_(serves)))
    return set((await session.execute(goals)).scalars())


async def _suggested(session: AsyncSession, tree: Tree, week: date, new: dict[UUID, WhySuggested]) -> list[Suggested]:
    """Not one that is for a later week, or that comes back by itself."""
    repeats = select(Series.item_id).where(Series.stopped_at.is_(None))
    later = Item.plan_from.is_not(None) & (Item.plan_from >= week + WEEK)
    query = listed().where(Item.id.in_(new), Item.id.not_in(repeats), Item.status != Status.PAUSED, ~later)
    items = await summaries(session, [(item, wait) for item, wait in (await session.execute(query)).all()])
    by_id = {each.id: each for each in items}
    parents = {each: tree.rows.get(tree.rows[each].parent_id) for each in new}
    return [
        Suggested(
            item=by_id[each],
            parent=None if (parent := parents[each]) is None else ItemRef(id=parent.id, title=parent.title),
            why=why,
            weeks_chosen=0,
            left_min=left_of(by_id[each]),
        )
        for each, why in new.items()
        if each in by_id
    ]


async def leave_out(session: AsyncSession, review: Review, left: set[UUID]) -> None:
    """What you took out, in a command: it isn't suggested again."""
    known = select(ReviewLeftOut.item_id).where(ReviewLeftOut.review_id == review.id)
    there = select(Item.id).where(Item.id.in_(left), Item.id.not_in(known)).order_by(Item.id)
    ids = {"user_id": await require_user(session), "review_id": review.id}
    rows = [{"id": uuid.uuid7(), "item_id": each} | ids for each in (await session.execute(there)).scalars()]
    if rows:
        await session.execute(insert(ReviewLeftOut), rows)


class KeepObjectives(Command[None]):
    """
    Next week's objectives, settled: those kept are chosen, those left are not, nor suggested at the next review.

    The rest of what is suggested stays so. Nothing is planned by it, whatever week it is.
    """

    command = "reviews.keep"
    review_id: UUID
    kept: SuggestedIds = ()
    left: SuggestedIds = ()

    async def apply(self, session: AsyncSession) -> Done[None]:
        review = await get_open(session, self.review_id, ReviewKind.WEEKLY)
        kept, left = list(dict.fromkeys(self.kept)), set(self.left) - set(self.kept)
        if kept:
            await open_items(session, kept)
            await choose(session, kept, review.week)
            back = delete(ReviewLeftOut).where(ReviewLeftOut.review_id == review.id, ReviewLeftOut.item_id.in_(kept))
            await session.execute(back)
        if left:
            await session.execute(delete(WeekObjective).where(WeekObjective.item_id.in_(left), same_week(review.week)))
            await dismiss(session, left, review.week)
            await leave_out(session, review, left)
        return Done(f"Kept {len(kept)} and left {len(left)} for the week of {review.week.isoformat()}", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.reviews.examples import example_review  # noqa: PLC0415 - examples open a review

        found = await example_review(session)
        return cls(review_id=found.review_id, kept=(found.project,), left=(found.objective,))
