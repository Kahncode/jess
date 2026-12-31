"""
A review opens: at its own time, or before it when you ask for it. One for each week, whatever you do meanwhile.

At its own time it takes the place of one still open from before. Asked for, it is the open one if there is one.
"""

import uuid
from datetime import date, datetime
from typing import Self
from uuid import UUID

from sqlalchemy import func, insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, Command, Done, NotFoundError, execute
from jess.commands.reviews.card import close_card, raise_review_card
from jess.commands.reviews.loose_ends import ask, find_questions
from jess.commands.reviews.rows import ReviewState, open_one, review_of
from jess.commands.reviews.weeks import nearest_week, week_of
from jess.commands.routines.running import outcome_of, show_parts
from jess.commands.routines.shipped import runs_by, shipped_routine
from jess.commands.routines.spec import RoutineView, Shipped
from jess.commands.runs.holds import holds_of
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.series import clock
from jess.db.review_models import WeeklyReview
from jess.db.time_models import Routine, Run, Wake
from jess.db.user import require_user

NAME = Shipped.WEEKLY_REVIEW
_LOCK = text("SELECT pg_advisory_xact_lock(hashtextextended('weekly-review:' || jess_user_id(), 0))")


class NoReviewError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("You removed the weekly review: undo that in Activity to have it back")


class OpenReview(Command[UUID]):
    """The review of a week, with what it asks about and its card. One still open before it is replaced."""

    command = "reviews.open"
    # Undoing the chat that opened it leaves it there, as its card
    apart = True
    week: date
    # The run its parts are of
    run_id: UUID

    async def apply(self, session: AsyncSession) -> Done[UUID]:
        if (before := await open_one(session)) is not None:
            over = update(WeeklyReview).where(WeeklyReview.id == before.id)
            await session.execute(over.values(state=ReviewState.REPLACED, ended_at=func.now()))
            await close_card(session, before.id)
        review_id = uuid.uuid7()
        values = {"id": review_id, "user_id": await require_user(session), "state": ReviewState.OPEN}
        await session.execute(insert(WeeklyReview).values(week=self.week, run_id=self.run_id, **values))
        await ask(session, review_id, await find_questions(session, self.week))
        await raise_review_card(session, review_id)
        return Done(f"The weekly review for the week of {self.week.isoformat()} is ready", review_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.reviews.examples import EXAMPLE_WEEK, example_run  # noqa: PLC0415 - it opens reviews

        return cls(week=EXAMPLE_WEEK, run_id=await example_run(session))


async def run_review(session: AsyncSession, routine: RoutineView, run_id: UUID) -> Outcome:
    """The script of the routine's run. Tried, it only shows its parts."""
    run = (await session.execute(select(Run).where(Run.id == run_id))).scalar_one()
    if run.trigger != "wake":
        return outcome_of(await show_parts(session, routine, run_id))
    from jess.commands.reviews.keeping_time import queue_time  # noqa: PLC0415 - it asks for this routine's next time

    # Once the run ended, the next one has its time kept
    await queue_time(session)
    await session.execute(_LOCK)
    for_at = await _time_of(session, run)
    if for_at is None and await open_one(session) is not None:
        return Outcome(result=RunResult.SILENT, output="Your weekly review is open already")
    now = clock.now()
    week = await (nearest_week(session, now) if for_at is None else week_of(session, routine.schedule, for_at))
    if await review_of(session, week) is not None:
        return Outcome(result=RunResult.SILENT, output="That week has its review already")
    await _open(session, routine, week, run_id)
    return Outcome(result=RunResult.DELIVER, output="Your weekly review is ready")


runs_by(NAME, run_review)


async def _time_of(session: AsyncSession, run: Run) -> datetime | None:
    """The review's own time that the run is for, before you moved it. None: you ran it yourself, now."""
    row = Routine
    query = select(Wake.due_at, row.id, row.run_now_at).join(row, row.id == Wake.routine_id)
    due_at, routine_id, run_now_at = (await session.execute(query.where(Wake.id == run.wake_id))).one()
    if due_at == run_now_at:
        return None
    return (await holds_of(session, routine_id)).natural(run.late_for or due_at)


async def open_review(session: AsyncSession, run_id: UUID) -> WeeklyReview:
    """The one open, else the nearest week's: opened now, before its time, when it wasn't yet."""
    await session.execute(_LOCK)
    if (row := await open_one(session)) is not None:
        return row
    week = await nearest_week(session, clock.now())
    if (row := await review_of(session, week)) is not None:
        return row
    if (routine := await shipped_routine(session, NAME)) is None:
        raise NoReviewError
    await _open(session, routine, week, run_id)
    row = await open_one(session)
    assert row is not None  # noqa: S101 - just opened
    return row


async def _open(session: AsyncSession, routine: RoutineView, week: date, run_id: UUID) -> None:
    await execute(session, OpenReview(week=week, run_id=run_id), actor=Actor.JESS)
    await show_parts(session, routine, run_id)
