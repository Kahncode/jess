"""The review itself: one row for each week, open until it is done, skipped, or replaced by the next one."""

from datetime import date, timedelta
from enum import StrEnum
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import CommandError, NotFoundError
from jess.db.review_models import WeeklyReview

_NEAR = timedelta(days=3)


class ReviewState(StrEnum):
    """Stored: never rename one."""

    OPEN = "open"
    DONE = "done"
    SKIPPED = "skipped"
    REPLACED = "replaced"


class ReviewNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such weekly review")


class ReviewOverError(CommandError):
    code = "review_over"

    def __init__(self, state: str) -> None:
        said = {"done": "done", "skipped": "skipped"}.get(state, "replaced by the next one")
        super().__init__(f"This weekly review is {said}")


async def get_review(session: AsyncSession, review_id: UUID, *, lock: bool = False) -> WeeklyReview:
    query = select(WeeklyReview).where(WeeklyReview.id == review_id).execution_options(populate_existing=True)
    row = (await session.execute(query.with_for_update() if lock else query)).scalar_one_or_none()
    if row is None:
        raise ReviewNotFoundError
    return row


async def get_open(session: AsyncSession, review_id: UUID) -> WeeklyReview:
    """Locked until the transaction ends: what you settle, on two devices at once, comes one after the other."""
    row = await get_review(session, review_id, lock=True)
    if row.state != ReviewState.OPEN:
        raise ReviewOverError(row.state)
    return row


async def open_one(session: AsyncSession) -> WeeklyReview | None:
    query = select(WeeklyReview).where(WeeklyReview.state == ReviewState.OPEN)
    return (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()


async def review_of(session: AsyncSession, week: date) -> WeeklyReview | None:
    """Whichever day the week started on when it was opened."""
    query = select(WeeklyReview).where(WeeklyReview.week.between(week - _NEAR, week + _NEAR))
    return (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()


async def previous(session: AsyncSession, week: date) -> WeeklyReview | None:
    """The review of the week before, whatever came of it."""
    return await review_of(session, week - timedelta(days=7))


async def latest(session: AsyncSession) -> WeeklyReview | None:
    """The open one, which may be before one that ended when you undid its end, or else the last."""
    is_open = WeeklyReview.state == ReviewState.OPEN
    query = select(WeeklyReview).order_by(is_open.desc(), WeeklyReview.week.desc()).limit(1)
    return (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()
