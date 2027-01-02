"""A review itself: open until it is done, skipped, or replaced by the next of its kind. One for each week or time."""

from datetime import date, timedelta
from enum import StrEnum
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import CommandError, NotFoundError
from jess.commands.reviews.kinds import ReviewKind, name_of
from jess.commands.routines.leaving_out import left_out
from jess.commands.series import clock
from jess.db.review_models import Review

_NEAR = timedelta(days=3)


class ReviewState(StrEnum):
    """Stored: never rename one."""

    OPEN = "open"
    DONE = "done"
    SKIPPED = "skipped"
    REPLACED = "replaced"


class ReviewNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such review")


class ReviewOverError(CommandError):
    code = "review_over"

    def __init__(self, review: Review) -> None:
        said = {"done": "done", "skipped": "skipped"}.get(review.state, "replaced by the next one")
        super().__init__(f"This {name_of(ReviewKind(review.kind))} is {said}")


async def get_review(
    session: AsyncSession, review_id: UUID, kind: ReviewKind | None = None, *, lock: bool = False
) -> Review:
    """With a `kind`, one of the other kind isn't there."""
    query = select(Review).where(Review.id == review_id).execution_options(populate_existing=True)
    row = (await session.execute(query.with_for_update() if lock else query)).scalar_one_or_none()
    if row is None or kind not in (None, row.kind):
        raise ReviewNotFoundError
    return row


async def get_open(session: AsyncSession, review_id: UUID, kind: ReviewKind | None = None) -> Review:
    """Locked until the transaction ends: what you settle, on two devices at once, comes one after the other."""
    row = await get_review(session, review_id, kind, lock=True)
    if row.state != ReviewState.OPEN:
        raise ReviewOverError(row)
    return row


async def off_in(session: AsyncSession, review: Review) -> frozenset[UUID]:
    """The spaces that are off, which an open review leaves out (tech §3.11). One that ended is shown whole."""
    return await left_out(session, clock.now()) if review.state == ReviewState.OPEN else frozenset()


async def open_one(session: AsyncSession, kind: ReviewKind) -> Review | None:
    query = select(Review).where(Review.kind == kind, Review.state == ReviewState.OPEN)
    return (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()


async def review_of(session: AsyncSession, kind: ReviewKind, day: date) -> Review | None:
    """
    The one for this day, or for one near it: the day a week starts on, or its time, may have changed since.

    Two goals reviews are that near only when you have them come every few days: the nearest is the one.
    """
    query = select(Review).where(Review.kind == kind, Review.for_day.between(day - _NEAR, day + _NEAR))
    found = (await session.execute(query.execution_options(populate_existing=True))).scalars().all()
    return min(found, key=lambda each: abs(each.for_day - day), default=None)


async def previous(session: AsyncSession, week: date) -> Review | None:
    """The review of the week before, whatever came of it."""
    return await review_of(session, ReviewKind.WEEKLY, week - timedelta(days=7))


async def latest(session: AsyncSession, kind: ReviewKind) -> Review | None:
    """The open one, which may be before one that ended when you undid its end, or else the last."""
    is_open = Review.state == ReviewState.OPEN
    query = select(Review).where(Review.kind == kind).order_by(is_open.desc(), Review.for_day.desc()).limit(1)
    return (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()
