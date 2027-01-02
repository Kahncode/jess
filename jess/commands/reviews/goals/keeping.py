"""Next quarter's objectives, settled: what you keep of what is suggested, and those of your own."""

from typing import Annotated, Self
from uuid import UUID

from pydantic import Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.goals.views import Goals, read_all
from jess.commands.injection.origins import outside_items
from jess.commands.items.change import ChangeItem
from jess.commands.items.common import Preset, get_item
from jess.commands.items.time_boxes import last_day
from jess.commands.layer import Command, CommandError, Done, NotFoundError
from jess.commands.objectives.commands import SuggestedIds
from jess.commands.reviews.goals.making import NewGoal, make_goal, serve
from jess.commands.reviews.goals.next_quarter import (
    NextQuarter,
    SuggestedObjective,
    WhyObjective,
    goals_ahead,
    next_quarter_of,
)
from jess.commands.reviews.goals.quarters import Quarters, how_it_went, read_said
from jess.commands.reviews.goals.saying import keep_word
from jess.commands.reviews.kinds import ReviewKind, quarter_name
from jess.commands.reviews.next_week import leave_out
from jess.commands.reviews.rows import get_open, off_in
from jess.db.review_models import Review, ReviewLeftOut


class NewObjective(NewGoal):
    """One of your own, for one of your goals for the year."""

    goal_id: UUID


Objectives = Annotated[tuple[NewObjective, ...], Field(max_length=50)]


class NotAnObjectiveSuggestedError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("The review suggests no such objective")


class NotForTheYearError(CommandError):
    status = 422
    code = "not_for_the_year"

    def __init__(self) -> None:
        super().__init__("An objective for a quarter is for a goal of that year")


async def read_next_quarter(session: AsyncSession, goals: Goals, review: Review) -> NextQuarter:
    query = select(ReviewLeftOut.item_id).where(ReviewLeftOut.review_id == review.id)
    left = set((await session.execute(query)).scalars())
    off = await off_in(session, review)
    left |= {each for each, row in goals.served.tree.rows.items() if row.space_id in off}
    found = next_quarter_of(goals, Quarters.of(review.for_day), await read_said(session, review), left)
    outside = await outside_items(session, [each.source_id for each in found.suggestions])
    for each in found.suggestions:
        each.untrusted |= each.source_id in outside
    return found


class KeepQuarter(Command[None]):
    """
    Those kept have the next quarter as their time box: one not reached moves to it, one suggested for a goal is made.

    How the last quarter went for one that moves stays in the review, as you said or as it was found.
    Those left aren't suggested again in this review. The rest of what is suggested stays so.
    """

    command = "reviews.keep_quarter"
    review_id: UUID
    # By their `source_id`
    kept: SuggestedIds = ()
    left: SuggestedIds = ()
    added: Objectives = ()
    tainted: bool = False

    async def apply(self, session: AsyncSession) -> Done[None]:
        review, goals = await get_open(session, self.review_id, ReviewKind.GOALS), await read_all(session)
        quarters, kept = Quarters.of(review.for_day), list(dict.fromkeys(self.kept))
        suggested = {each.source_id: each for each in (await read_next_quarter(session, goals, review)).suggestions}
        if not {*kept, *self.left} <= suggested.keys():
            raise NotAnObjectiveSuggestedError
        if not {each.goal_id for each in self.added} <= set(goals_ahead(goals, quarters)):
            raise NotForTheYearError
        box, said = (quarters.planned, last_day(quarters.planned)), await read_said(session, review)
        for each in kept:
            if (late := suggested[each].goal) is not None:
                await keep_word(session, review.id, each, said.get(each, how_it_went(late)))
            await self._keep(session, suggested[each], box)
        for each in self.added:
            goal = await get_item(session, each.goal_id)
            new = NewGoal(title=each.title, measure=each.measure)
            made = await make_goal(session, new, Preset.OBJECTIVE, goal.space_id, box, tainted=self.tainted)
            await serve(session, made, goal.id)
        if left := set(self.left) - set(kept):
            await leave_out(session, review, left)
        number = len(kept) + len(self.added)
        return Done(f"Kept {number} objectives and left {len(left)} for {quarter_name(quarters.planned)}", None)

    async def _keep(self, session: AsyncSession, one: SuggestedObjective, box: tuple) -> None:
        if one.why is WhyObjective.NOT_REACHED:
            change = ChangeItem(item_id=one.source_id, time_box_start=box[0], time_box_end=box[1])
            await change.apply(session)
            return
        goal, tainted = await get_item(session, one.serves[0].id), self.tainted or one.untrusted
        new = NewGoal(title=one.title[:500], measure=one.measure)
        made = await make_goal(session, new, Preset.OBJECTIVE, goal.space_id, box, tainted=tainted)
        await serve(session, made, goal.id)
        if one.measure is None:
            # What it is to finish is its work
            await serve(session, one.source_id, made)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.reviews.goals.examples import example_goals_review  # noqa: PLC0415 - it opens a review

        found = await example_goals_review(session)
        return cls(
            review_id=found.review_id,
            kept=(found.ahead,),
            left=(found.objective,),
            added=(NewObjective(goal_id=found.ahead, title="Join a club"),),
        )
