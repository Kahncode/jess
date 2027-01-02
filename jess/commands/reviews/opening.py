"""
A review opens: at its own time, or before it when you ask for it.

There is one for each week, or for each time of a goals review, whatever you do meanwhile.

At its own time it takes the place of one still open from before. Asked for, it is the open one if there is one.
"""

import uuid
from datetime import date, datetime
from typing import Self
from uuid import UUID

from sqlalchemy import func, insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import zone_or_utc
from jess.commands.items.time_boxes import nearest_quarter
from jess.commands.layer import Actor, Command, Done, NotFoundError, execute
from jess.commands.reviews.card import close_card, raise_review_card
from jess.commands.reviews.kinds import ReviewKind, name_of, said, words_of
from jess.commands.reviews.loose_ends import ask, find_questions
from jess.commands.reviews.other_goals import go_through
from jess.commands.reviews.rows import ReviewState, get_review, latest, open_one, review_of
from jess.commands.reviews.weeks import nearest_week, week_of
from jess.commands.routines.hours import your_hours
from jess.commands.routines.running import outcome_of, show_parts
from jess.commands.routines.shipped import runs_by, shipped_routine
from jess.commands.routines.spec import RoutineView
from jess.commands.runs.holds import holds_of
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.series import clock
from jess.db.review_models import Review
from jess.db.time_models import Routine, Run, Wake
from jess.db.user import require_user

_LOCK = text("SELECT pg_advisory_xact_lock(hashtextextended('reviews:' || jess_user_id(), 0))")


class NoReviewError(NotFoundError):
    def __init__(self, kind: ReviewKind) -> None:
        super().__init__(f"You removed the {name_of(kind)}: undo that in Activity to have it back")


class OpenReview(Command[UUID]):
    """A review, with what it asks about and its card. One of its kind still open before it is replaced."""

    command = "reviews.open"
    # Undoing the chat that opened it leaves it there, as its card
    apart = True
    kind: ReviewKind
    # The first day of the week a weekly one plans, or the day a goals review is for
    for_day: date
    # The run its parts are of
    run_id: UUID

    async def apply(self, session: AsyncSession) -> Done[UUID]:
        if (before := await open_one(session, self.kind)) is not None:
            over = update(Review).where(Review.id == before.id)
            await session.execute(over.values(state=ReviewState.REPLACED, ended_at=func.now()))
            await close_card(session, before)
        review_id = uuid.uuid7()
        values = {"id": review_id, "user_id": await require_user(session), "state": ReviewState.OPEN}
        values |= {"kind": self.kind, "for_day": self.for_day, "run_id": self.run_id}
        await session.execute(insert(Review).values(**values))
        review = await get_review(session, review_id)
        await ask(session, review_id, await find_questions(session, self.kind, self.for_day))
        if self.kind is ReviewKind.WEEKLY:
            await go_through(session, review)
        await raise_review_card(session, self.kind, review_id)
        return Done(f"The {said(review)} is ready", review_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.reviews.examples import EXAMPLE_WEEK, example_run  # noqa: PLC0415 - it opens reviews

        return cls(kind=ReviewKind.WEEKLY, for_day=EXAMPLE_WEEK, run_id=await example_run(session))


async def run_review(session: AsyncSession, routine: RoutineView, run_id: UUID) -> Outcome:
    """The script of the routine's run. Tried, it only shows its parts."""
    run = (await session.execute(select(Run).where(Run.id == run_id))).scalar_one()
    if run.trigger != "wake":
        return outcome_of(await show_parts(session, routine, run_id))
    from jess.commands.reviews.keeping_time import queue_time  # noqa: PLC0415 - it asks for this routine's next time

    # Once the run ended, the next one has its time kept
    await queue_time(session)
    await session.execute(_LOCK)
    for_at, kind = await _time_of(session, run), _kind_of(routine)
    if for_at is None and await open_one(session, kind) is not None:
        return Outcome(result=RunResult.SILENT, output=f"Your {name_of(kind)} is open already")
    day = await _day_now(session, kind, routine) if for_at is None else await _day_of(session, kind, routine, for_at)
    there = await (_last_for if for_at is None else review_of)(session, kind, day)
    if there is not None:
        return Outcome(result=RunResult.SILENT, output=words_of(kind).there)
    await _open(session, routine, kind, day, run_id)
    return Outcome(result=RunResult.DELIVER, output=f"Your {name_of(kind)} is ready")


for _kind in ReviewKind:
    runs_by(words_of(_kind).shipped, run_review)


def _kind_of(routine: RoutineView) -> ReviewKind:
    return next(each for each in ReviewKind if words_of(each).shipped is routine.shipped)


async def _day_of(session: AsyncSession, kind: ReviewKind, routine: RoutineView, for_at: datetime) -> date:
    """Which one comes at this time, its own."""
    if kind is ReviewKind.WEEKLY:
        return await week_of(session, routine.schedule, for_at)
    return for_at.astimezone(await zone_or_utc(session)).date()


async def _day_now(session: AsyncSession, kind: ReviewKind, routine: RoutineView) -> date:
    """Which one you ask for now: a goals review is the next to come, when that is for the same quarter."""
    now = clock.now()
    if kind is ReviewKind.WEEKLY:
        return await nearest_week(session, now)
    today = now.astimezone(await zone_or_utc(session)).date()
    comes_at = (await your_hours(session)).next_time(routine.schedule, now)
    if comes_at is None:
        return today
    day = await _day_of(session, kind, routine, comes_at)
    return day if nearest_quarter(day) == nearest_quarter(today) else today


async def _last_for(session: AsyncSession, kind: ReviewKind, day: date) -> Review | None:
    """The one there is when you ask: of that week, or the last of that quarter."""
    if kind is ReviewKind.WEEKLY:
        return await review_of(session, kind, day)
    last = await latest(session, kind)
    return last if last is not None and nearest_quarter(last.for_day) == nearest_quarter(day) else None


async def _time_of(session: AsyncSession, run: Run) -> datetime | None:
    """The review's own time that the run is for, before you moved it. None: you ran it yourself, now."""
    row = Routine
    query = select(Wake.due_at, row.id, row.run_now_at).join(row, row.id == Wake.routine_id)
    due_at, routine_id, run_now_at = (await session.execute(query.where(Wake.id == run.wake_id))).one()
    if due_at == run_now_at:
        return None
    return (await holds_of(session, routine_id)).natural(run.late_for or due_at)


async def open_review(session: AsyncSession, kind: ReviewKind, run_id: UUID) -> Review:
    """The one open, else the nearest week's or quarter's: opened now, before its time, when it wasn't yet."""
    await session.execute(_LOCK)
    if (row := await open_one(session, kind)) is not None:
        return row
    if (routine := await shipped_routine(session, words_of(kind).shipped)) is None:
        raise NoReviewError(kind)
    day = await _day_now(session, kind, routine)
    if (row := await _last_for(session, kind, day)) is not None:
        return row
    await _open(session, routine, kind, day, run_id)
    row = await open_one(session, kind)
    assert row is not None  # noqa: S101 - just opened
    return row


async def _open(session: AsyncSession, routine: RoutineView, kind: ReviewKind, day: date, run_id: UUID) -> None:
    await execute(session, OpenReview(kind=kind, for_day=day, run_id=run_id), actor=Actor.JESS)
    await show_parts(session, routine, run_id)
