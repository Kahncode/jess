"""
The run that words the coaching of a routine, and picks what it asks. No tools, and no command: your answer is yours.

When it fails, for want of a model, at a spending limit or for any other reason, its rows are there alone.
"""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import zone_or_utc
from jess.commands.coaching.questions import keep_question
from jess.commands.coaching.trying import Try
from jess.commands.coaching.wording import coach
from jess.commands.layer import CommandError
from jess.commands.reviews.kinds import ReviewKind
from jess.commands.reviews.weeks import nearest_week
from jess.commands.routines.chaining import start_next
from jess.commands.routines.rows import routine_of
from jess.commands.routines.word_run import row_here
from jess.commands.runs.agents import agent_job, queue_run
from jess.commands.runs.leases import HeldRun, NewRun, RunKind, finish_in
from jess.commands.runs.registry import Outcome, RunResult
from jess.db.fencing import RunStoppedError
from jess.db.pause import JessIsUpdatingError
from jess.db.review_models import Review
from jess.db.routine_models import RoutineRun, RoutineRunPart
from shared.core.logging import get_logger


async def queue_coaching(session: AsyncSession, tainted: bool) -> UUID:  # noqa: FBT001 - as `PartKind` calls it
    return await queue_run(session, coach_part, NewRun(RunKind.MODEL, "background", tainted=tainted))


@agent_job(name="coaching.run")
async def coach_part(held: HeldRun) -> None:
    async with held.record.transaction() as session:
        query = select(RoutineRunPart, RoutineRun).join(RoutineRun, RoutineRun.run_id == RoutineRunPart.run_id)
        part, routine = (await session.execute(query.where(RoutineRunPart.part_run_id == held.id))).one()
    held.routine = routine_of(routine.routine_id)
    ended, asked = await _ended(held, part, routine)
    async with held.record.transaction() as session:
        await finish_in(session, held, ended)
        if asked is not None:
            await keep_question(session, part.id, asked)
        # Your own parts after it wait for it, as for any
        await start_next(session, routine.run_id)


async def _ended(held: HeldRun, part: RoutineRunPart, routine: RoutineRun) -> tuple[Outcome, Try | None]:
    from jess.commands.coaching.rows import read_facts  # noqa: PLC0415 - it registers the part, which queues this run

    try:
        async with held.record.transaction() as session:
            zone = await zone_or_utc(session)
            review = select(Review.for_day).where(Review.run_id == routine.run_id, Review.kind == ReviewKind.WEEKLY)
            week = (await session.execute(review)).scalar_one_or_none()
            week = week or await nearest_week(session, routine.created_at)
            facts = await read_facts(session, routine.created_at, week)
        rows = [row_here(each, zone) for each in part.rows]
        # Of what it shows alone
        trials = [each.trial for each in facts if each.trial and each.row.text in {row.text for row in rows}]
        now = routine.created_at.astimezone(zone).replace(tzinfo=None, microsecond=0)
        said = await coach(held, now, rows, trials)
    except RunStoppedError, JessIsUpdatingError:
        raise
    except CommandError as error:
        return Outcome(result=RunResult.FAILED, output=f"Shown without words: {error}"), None
    except Exception as error:  # noqa: BLE001 - whatever stops it, its rows are there
        get_logger().exception("The coaching failed", run=str(held.id))
        return Outcome(result=RunResult.FAILED, output=type(error).__name__), None
    return Outcome(result=RunResult.DELIVER, output=said.text), None if said.ask is None else trials[said.ask - 1]
