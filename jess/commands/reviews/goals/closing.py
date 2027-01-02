"""
The year closes (features §10, D208): each goal whose year is over ends, as you say it went, and the next year's are set.

What is still open for a goal that ends goes on: in the goal you set after it, else where that goal was. Its key results
end with it.
"""

from datetime import date, timedelta
from typing import Self
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.goals.views import Goals, read_all
from jess.commands.goals.work import GOALS
from jess.commands.items.circles import check_moved
from jess.commands.items.common import OPEN_STATUSES, Preset, get_item, quoted
from jess.commands.items.lifecycle import Complete
from jess.commands.items.links import LinkKind
from jess.commands.items.structure import put_under
from jess.commands.items.time_boxes import is_quarter, year_from
from jess.commands.layer import Command, CommandError, Done
from jess.commands.reviews.goals.making import NewGoal, make_goal, serve
from jess.commands.reviews.goals.quarters import HowItWent, Quarters, how_it_went, over, read_said
from jess.commands.reviews.goals.saying import HOW_WORDS, keep_word
from jess.commands.reviews.kinds import ReviewKind
from jess.commands.reviews.rows import get_open, off_in
from jess.db.item_models import Item, ItemLink
from jess.db.review_models import Review

_DAY = timedelta(days=1)


class NotOverError(CommandError):
    code = "not_over"

    def __init__(self) -> None:
        super().__init__("Only a goal whose year is over ends in this review")


class NotTheLastError(CommandError):
    code = "not_the_last"

    def __init__(self) -> None:
        super().__init__("The goals of the next year are set in the last review of this one")


async def _end(session: AsyncSession, goals: Goals, goal: Item, after: UUID | None) -> None:
    """Finish it. What is open in it goes to the goal set after it, or to what it was in."""
    tree, ends, left = goals.served.tree, [goal.id], list(goals.served.tree.under.get(goal.id, ()))
    moved: list[UUID] = []
    while left:
        each = left.pop()
        if _is_key_result(goals, each):
            ends.append(each)
        elif tree.rows[each].status in OPEN_STATUSES:
            await put_under(session, each, after or goal.parent_id)
            moved.append(each)
            continue
        left += tree.under.get(each, ())
    if after is not None:
        query = select(ItemLink.from_item_id).join(Item, Item.id == ItemLink.from_item_id)
        query = query.where(ItemLink.kind == LinkKind.SERVES, ItemLink.to_item_id.in_(ends))
        still = query.where(Item.status.in_(OPEN_STATUSES), Item.id.not_in([*ends, after])).order_by(Item.id)
        for each in dict.fromkeys((await session.execute(still)).scalars()):
            await serve(session, each, after)
    # From the inside out: one with something open in it isn't finished
    for each in reversed(ends):
        await Complete(item_id=each).apply(session)
    # Only now: halfway, one could wait for another that has yet to move
    await check_moved(session, moved)


def _is_key_result(goals: Goals, item_id: UUID) -> bool:
    """A goal in it that has no quarter of its own to go on in."""
    item = goals.items.get(item_id)
    if item is None or item.preset not in GOALS or item.status not in OPEN_STATUSES:
        return False
    return not is_quarter(item.time_box_start, item.time_box_end)


async def end_the_year(session: AsyncSession, review: Review) -> None:
    """As the review is done: those you didn't end yourself, each as it went. Those of a space that is off wait for the next."""
    quarters = Quarters.of(review.for_day)
    said, goals = await read_said(session, review), await read_all(session)
    off = await off_in(session, review)
    ends = [each for each in over(goals, quarters) if goals.items[each].space_id not in off]
    for each in ends:
        await keep_word(session, review.id, each, said.get(each, how_it_went(goals.view(each))))
    for each in ends:
        # Read again: what one left open may be in the next
        await _end(session, await read_all(session), await get_item(session, each), None)


def _year_after(end: date, quarters: Quarters) -> tuple[date, date]:
    """The first year on from there that isn't over in its turn: a goal that ends may be years old."""
    begins = end + _DAY
    while (ends := year_from(begins)) <= quarters.ended_on:
        begins = ends + _DAY
    return begins, ends


class EndGoal(Command[None]):
    """A goal whose year is over ends, as you say it went. With `after`, the one you set for the year after it."""

    command = "reviews.end_goal"
    review_id: UUID
    item_id: UUID
    how: HowItWent
    after: NewGoal | None = None
    tainted: bool = False

    async def apply(self, session: AsyncSession) -> Done[None]:
        review, goals = await get_open(session, self.review_id, ReviewKind.GOALS), await read_all(session)
        goal = await get_item(session, self.item_id)
        quarters = Quarters.of(review.for_day)
        if goal.id not in over(goals, quarters):
            raise NotOverError
        await keep_word(session, review.id, goal.id, self.how)
        made, said = None, f"{quoted(goal.title)} ended, {HOW_WORDS[self.how]}"
        if self.after is not None:
            assert goal.time_box_end is not None  # noqa: S101 - its year is over
            box, tainted = _year_after(goal.time_box_end, quarters), self.tainted or goal.tainted
            made = await make_goal(session, self.after, Preset(goal.preset), goal.space_id, box, tainted=tainted)
            said += f". After it: {quoted(self.after.title)}"
        await _end(session, goals, goal, made)
        return Done(said, None, space_id=goal.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.reviews.goals.examples import example_goals_review  # noqa: PLC0415 - it opens a review

        found = await example_goals_review(session)
        after = NewGoal(title="Run a marathon")
        return cls(review_id=found.review_id, item_id=found.year, how=HowItWent.PARTLY_REACHED, after=after)


class AddYearGoal(Command[None]):
    """A new goal for the year to come, in the last review of the year."""

    command = "reviews.add_year_goal"
    review_id: UUID
    space_id: UUID
    goal: NewGoal
    tainted: bool = False

    async def apply(self, session: AsyncSession) -> Done[None]:
        review = await get_open(session, self.review_id, ReviewKind.GOALS)
        quarters = Quarters.of(review.for_day)
        if not quarters.closes_the_year:
            raise NotTheLastError
        box = (date(quarters.planned.year, 1, 1), date(quarters.planned.year, 12, 31))
        await make_goal(session, self.goal, Preset.GOAL, self.space_id, box, tainted=self.tainted)
        return Done(f"Set {quoted(self.goal.title)} for {quarters.planned.year}", None, space_id=self.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.items.create import example_space  # noqa: PLC0415 - with what it opens
        from jess.commands.reviews.goals.examples import example_goals_review  # noqa: PLC0415 - it opens a review

        found = await example_goals_review(session)
        space_id = await example_space(session)
        return cls(review_id=found.review_id, space_id=space_id, goal=NewGoal(title="Read more"))
