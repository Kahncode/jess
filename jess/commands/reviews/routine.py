"""The parts of the weekly review Jess ships (`jess.commands.routines.shipped`): what each gives, as a run keeps it."""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID, uuid7

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.goals.standing import Going
from jess.commands.goals.views import read_all
from jess.commands.injection.origins import outside_items
from jess.commands.reviews.asking import About
from jess.commands.reviews.kinds import ReviewKind
from jess.commands.reviews.last_week import How, read_last_week
from jess.commands.reviews.loose_ends import find_questions
from jess.commands.reviews.next_week import read_next_week
from jess.commands.reviews.other_goals import due_goals, read_other_goals
from jess.commands.reviews.rows import open_one
from jess.commands.reviews.weeks import nearest_week
from jess.commands.routines.kinds import NoSettings, PartKind, PartRow, RowLink, register_part
from jess.db.item_models import Item
from jess.db.review_models import Review, ReviewQuestion

_HOW = {How.DONE: "done", How.PARTLY_DONE: "partly done", How.NOT_TOUCHED: "not touched"}
GOING = {
    Going.ON_TRACK: "on track",
    Going.BEHIND: "behind",
    Going.REACHED: "reached",
    Going.UNKNOWN: None,
}
ABOUT = {
    About.NO_STEP: "no next step",
    About.NEVER: "you never get to it",
    About.IN_THE_WAY: "what is in the way?",
    About.NUMBER: "where is it now?",
    About.NOTHING_SERVES: "nothing serves it",
    About.BEHIND: "behind",
    About.NOT_MOVED: "it didn't move",
}


async def _review(session: AsyncSession, now: datetime) -> tuple[Review, bool]:
    """The one open, or what the nearest week's would be, and whether it is there."""
    if (row := await open_one(session, ReviewKind.WEEKLY)) is not None:
        return row, True
    return Review(id=uuid7(), kind=ReviewKind.WEEKLY, for_day=await nearest_week(session, now), state="open"), False


async def _last_week(session: AsyncSession, _: NoSettings, now: datetime) -> Sequence[PartRow]:
    review, _there = await _review(session, now)
    found = await read_last_week(session, review.week)
    return await item_rows(session, [(each.item.id, _HOW[each.how]) for each in found])


async def _goals(session: AsyncSession, _: NoSettings, now: datetime) -> Sequence[PartRow]:
    review, there = await _review(session, now)
    if there:
        goals = await read_other_goals(session, review)
    else:
        every = await read_all(session)
        goals = [every.view(each) for each in await due_goals(session, review)]
    return await item_rows(session, [(each.id, GOING[each.going]) for each in goals])


async def _loose_ends(session: AsyncSession, _: NoSettings, now: datetime) -> Sequence[PartRow]:
    review, there = await _review(session, now)
    if there:
        row = ReviewQuestion
        query = select(row.about, row.item_id).where(row.review_id == review.id).order_by(row.position)
        questions = [(About(about), item_id) for about, item_id in await session.execute(query)]
    else:
        questions = await find_questions(session, ReviewKind.WEEKLY, review.week)
    return await item_rows(session, [(item_id, ABOUT[about]) for about, item_id in questions])


async def _objectives(session: AsyncSession, _: NoSettings, now: datetime) -> Sequence[PartRow]:
    review, _there = await _review(session, now)
    found = await read_next_week(session, review, now)
    return await item_rows(session, [(each.item.id, None) for each in (*found.objectives, *found.suggestions)])


async def _plan(_: AsyncSession, __: NoSettings, ___: datetime) -> Sequence[PartRow]:
    return []  # what it planned is read with the review


async def item_rows(session: AsyncSession, said: Sequence[tuple[UUID, str | None]]) -> list[PartRow]:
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


register_part(
    PartKind("review.last_week", "Last week", NoSettings, _last_week, "Your objectives, and what came of each")
)
register_part(PartKind("review.goals", "Your goals", NoSettings, _goals, "Those not for a year, and how each goes"))
register_part(
    PartKind(
        "review.loose_ends",
        "Loose ends",
        NoSettings,
        _loose_ends,
        "Numbers only you know, projects with no next step, what you never get to",
    )
)
register_part(
    PartKind("review.objectives", "Next week's objectives", NoSettings, _objectives, "Those not done, and new ones")
)
register_part(PartKind("review.plan", "Plan my week", NoSettings, _plan, "Your objectives, in your calendar"))
