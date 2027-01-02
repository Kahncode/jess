"""The parts of the goals review Jess ships (`jess.commands.routines.shipped`): what each gives, as a run keeps it."""

from collections.abc import Sequence
from datetime import datetime
from uuid import UUID, uuid7

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import zone_or_utc
from jess.commands.goals.views import read_all
from jess.commands.injection.origins import outside_items
from jess.commands.reviews.goals.keeping import read_next_quarter
from jess.commands.reviews.goals.quarters import Quarters, quarter_goals, read_said, year_goals
from jess.commands.reviews.goals.saying import HOW_WORDS
from jess.commands.reviews.goals.stalled import find_stalled
from jess.commands.reviews.kinds import ReviewKind
from jess.commands.reviews.routine import ABOUT, GOING, item_rows
from jess.commands.reviews.rows import open_one
from jess.commands.routines.kinds import NoSettings, PartKind, PartRow, RowLink, register_part
from jess.db.review_models import Review


async def _review(session: AsyncSession, now: datetime) -> Review:
    """The one open, or what one for today would be."""
    if (row := await open_one(session, ReviewKind.GOALS)) is not None:
        return row
    today = now.astimezone(await zone_or_utc(session)).date()
    return Review(id=uuid7(), kind=ReviewKind.GOALS, for_day=today, state="open")


async def _year(session: AsyncSession, _: NoSettings, now: datetime) -> Sequence[PartRow]:
    review, goals = await _review(session, now), await read_all(session, now)
    found = year_goals(goals, Quarters.of(review.for_day), await read_said(session, review))
    said: list[tuple[UUID, str | None]] = [
        (each.goal.id, HOW_WORDS[each.how] if each.is_over else GOING[each.goal.going]) for each in found
    ]
    return await item_rows(session, said)


async def _last_quarter(session: AsyncSession, _: NoSettings, now: datetime) -> Sequence[PartRow]:
    review, goals = await _review(session, now), await read_all(session, now)
    found = quarter_goals(goals, Quarters.of(review.for_day), await read_said(session, review))
    return await item_rows(session, [(each.goal.id, HOW_WORDS[each.how]) for each in found])


async def _stalled(session: AsyncSession, _: NoSettings, now: datetime) -> Sequence[PartRow]:
    review, goals = await _review(session, now), await read_all(session, now)
    found = find_stalled(goals, Quarters.of(review.for_day))
    return await item_rows(session, [(item_id, ABOUT[about]) for about, item_id in found])


async def _next_quarter(session: AsyncSession, _: NoSettings, now: datetime) -> Sequence[PartRow]:
    review, goals = await _review(session, now), await read_all(session, now)
    found = (await read_next_quarter(session, goals, review)).suggestions
    outside = await outside_items(session, [each.source_id for each in found])
    return [
        PartRow(
            text=each.title,
            untrusted=each.source_id in outside,
            link=RowLink(to="item", id=str(each.source_id)),
        )
        for each in found
    ]


for _name, _label, _rows, _about in (
    ("year", "Your year", _year, "Each goal for the year, where it is and where it should be"),
    ("last_quarter", "Last quarter", _last_quarter, "Its objectives, and how each ended"),
    ("stalled", "What stalled", _stalled, "Goals behind, numbers that didn't move, goals nothing serves"),
    ("next_quarter", "Next quarter's objectives", _next_quarter, "Those not reached, and new ones for your goals"),
):
    register_part(PartKind(f"goals_review.{_name}", _label, NoSettings, _rows, _about))
