"""What Jess ships as the weekly review: a ritual you answer, two hours before your work week ends, and its parts."""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID, uuid7

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.injection.origins import outside_items
from jess.commands.reviews.asking import About
from jess.commands.reviews.last_week import How, read_last_week
from jess.commands.reviews.loose_ends import find_questions
from jess.commands.reviews.next_week import read_next_week
from jess.commands.reviews.opening import NAME, run_review
from jess.commands.reviews.rows import open_one
from jess.commands.reviews.weeks import nearest_week
from jess.commands.rituals.kinds import NoSettings, PartKind, PartRow, RowLink, register_part
from jess.commands.rituals.schedule import Follows, FollowsHours
from jess.commands.rituals.shipping import Shipped, register_shipped
from jess.commands.rituals.spec import BuiltInPart, RitualPartSpec, RitualSpec
from jess.db.item_models import Item
from jess.db.review_models import ReviewQuestion, WeeklyReview

_HOW = {How.DONE: "done", How.PARTLY_DONE: "partly done", How.NOT_TOUCHED: "not touched"}
_ABOUT = {
    About.NO_STEP: "no next step",
    About.NEVER: "you never get to it",
    About.IN_THE_WAY: "what is in the way?",
}


async def _review(session: AsyncSession, now: datetime) -> tuple[WeeklyReview, bool]:
    """The one open, or what the nearest week's would be, and whether it is there."""
    if (row := await open_one(session)) is not None:
        return row, True
    return WeeklyReview(id=uuid7(), week=await nearest_week(session, now), state="open"), False


async def _last_week(session: AsyncSession, _: NoSettings, now: datetime) -> Sequence[PartRow]:
    review, _there = await _review(session, now)
    found = await read_last_week(session, review.week)
    return await _rows(session, [(each.item.id, _HOW[each.how]) for each in found])


async def _loose_ends(session: AsyncSession, _: NoSettings, now: datetime) -> Sequence[PartRow]:
    review, there = await _review(session, now)
    if there:
        row = ReviewQuestion
        query = select(row.about, row.item_id).where(row.review_id == review.id).order_by(row.position)
        questions = [(About(about), item_id) for about, item_id in await session.execute(query)]
    else:
        questions = await find_questions(session, review.week)
    return await _rows(session, [(item_id, _ABOUT[about]) for about, item_id in questions])


async def _objectives(session: AsyncSession, _: NoSettings, now: datetime) -> Sequence[PartRow]:
    review, _there = await _review(session, now)
    found = await read_next_week(session, review, now)
    return await _rows(session, [(each.item.id, None) for each in (*found.objectives, *found.suggestions)])


async def _plan(_: AsyncSession, __: NoSettings, ___: datetime) -> Sequence[PartRow]:
    return []  # what it planned is read with the review


async def _rows(session: AsyncSession, said: Sequence[tuple[UUID, str | None]]) -> list[PartRow]:
    ids = [item_id for item_id, _ in said]
    titles = {row.id: row.title for row in await session.execute(select(Item.id, Item.title).where(Item.id.in_(ids)))}
    outside = await outside_items(session, ids)
    return [
        PartRow(
            text=titles[item_id] if words is None else f"{titles[item_id]}: {words}",
            untrusted=item_id in outside,
            link=RowLink(to="item", id=str(item_id)),
        )
        for item_id, words in said
    ]


LAST_WEEK = register_part(
    PartKind("review.last_week", "Last week", NoSettings, _last_week, "Your objectives, and what came of each")
)
LOOSE_ENDS = register_part(
    PartKind(
        "review.loose_ends", "Loose ends", NoSettings, _loose_ends, "Projects with no next step, what you never get to"
    )
)
OBJECTIVES = register_part(
    PartKind("review.objectives", "Next week's objectives", NoSettings, _objectives, "Those not done, and new ones")
)
PLAN = register_part(PartKind("review.plan", "Plan my week", NoSettings, _plan, "Your objectives, in your calendar"))

WEEKLY_REVIEW = register_shipped(
    Shipped(
        NAME,
        RitualSpec(
            name="Weekly review",
            schedule=FollowsHours(follows=Follows.WORK_WEEK_END),
            answered=True,
            parts=tuple(
                RitualPartSpec(part=BuiltInPart(kind=each.name)) for each in (LAST_WEEK, LOOSE_ENDS, OBJECTIVES, PLAN)
            ),
        ),
        run_review,
    )
)
