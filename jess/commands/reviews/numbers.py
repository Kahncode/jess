"""
The numbers only you know (features §10, D204): asked among the weekly review's loose ends when it is time to.

A number asked each month is asked once a month: from the last time you said it, and from the last review that asked.
"""

from calendar import monthrange
from collections.abc import Iterator
from datetime import date, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.goals.common import Method
from jess.commands.goals.views import Goals, read_all
from jess.commands.items.common import OPEN_STATUSES, ReviewRhythm
from jess.commands.reviews.asking import About
from jess.commands.reviews.rows import ReviewState
from jess.db.review_models import Review, ReviewQuestion

_MONTHS = {ReviewRhythm.MONTHLY: 1, ReviewRhythm.QUARTERLY: 3, ReviewRhythm.YEARLY: 12}
# A month isn't whole weeks: the review nearest to it counts
_NEAR = timedelta(days=3)


def is_time(rhythm: ReviewRhythm, last: date | None, day: date) -> bool:
    """Whether what was last looked at then is to be again on this day."""
    if last is None:
        return True
    if rhythm is ReviewRhythm.WEEKLY:
        return day >= last + timedelta(days=7) - _NEAR
    years, month = divmod(last.month - 1 + _MONTHS[rhythm], 12)
    year, month = last.year + years, month + 1
    return day >= date(year, month, min(last.day, monthrange(year, month)[1])) - _NEAR


def is_asked_about(goals: Goals, item_id: UUID) -> bool:
    """Open, begun, and neither it nor what it is in is paused for Jess."""
    item, tree = goals.items[item_id], goals.served.tree
    if item.status not in OPEN_STATUSES or item.state != "active" or item_id not in tree.rows:
        return False
    if item.time_box_start is not None and item.time_box_start > goals.today:
        return False
    return not any(tree.rows[each].jess_paused for each in tree.line(item_id))


def same_number(goals: Goals, item_id: UUID) -> list[UUID]:
    """The goals for this one that go by the same number of yours, such as its objective for a quarter."""
    mine = goals.known[item_id].measure
    found = []
    for each in sorted(goals.served.all_for(item_id) & goals.known.keys()):
        measure = goals.known[each].measure
        same = (measure.method, measure.name, measure.unit) == (Method.ASKED, mine.name, mine.unit)
        if same and is_asked_about(goals, each):
            found.append(each)
    return found


def _asked(goals: Goals) -> Iterator[tuple[UUID, ReviewRhythm]]:
    asked = [
        each
        for each, known in goals.known.items()
        if known.measure.method == Method.ASKED and each in goals.items and is_asked_about(goals, each)
    ]
    again = {same for each in asked for same in same_number(goals, each)}
    yield from ((each, ReviewRhythm(goals.known[each].measure.asked_every)) for each in asked if each not in again)


def unsaid(goals: Goals) -> list[UUID]:
    """Those you didn't say for as long as their rhythm."""
    found = []
    for each, rhythm in _asked(goals):
        readings = goals.known[each].readings
        last = readings[-1].read_at.astimezone(goals.zone).date() if readings else None
        if is_time(rhythm, last, goals.today):
            found.append(each)
    return found


async def find_numbers(session: AsyncSession, week: date) -> list[UUID]:
    """What the review that plans this week asks for, the oldest goal first."""
    goals, row = await read_all(session), ReviewQuestion
    query = select(row.item_id, func.max(Review.for_day)).join(Review, Review.id == row.review_id)
    query = query.where(row.about == About.NUMBER, Review.state == ReviewState.DONE).group_by(row.item_id)
    asked = dict((await session.execute(query)).all())
    rhythms = dict(_asked(goals))
    return sorted(each for each in unsaid(goals) if is_time(rhythms[each], asked.get(each), week))
