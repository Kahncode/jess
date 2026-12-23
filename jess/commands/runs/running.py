"""
A run's job (tech §3.1): it runs the routine's script, records its result and output, and moves its wake on.

All in the job's transaction: the script's writes commit with its result, or not at all. A script that raises rolls
its own writes back and ends `failed`, with the error as its output. A job cut short (an update's interrupt, a worker
stopped) records nothing: its run stays running until the worker's loop marks it interrupted
(`jess.commands.runs.starting`).
"""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, execute
from jess.commands.runs.registry import ROUTINES, Outcome, Routine, RunResult
from jess.commands.runs.routines import TurnOnRoutine, is_on
from jess.db.time_models import OUTPUT_LENGTH, Run, Wake
from jess.jobs import job
from shared.core.logging import get_logger


async def record_outcome(session: AsyncSession, run_id: UUID, outcome: Outcome) -> datetime:
    """Record how the run ended, once, and return when."""
    statement = (
        update(Run)
        .where(Run.id == run_id, Run.status == "running")
        .values(
            status="finished",
            result=outcome.result.value,
            output=outcome.output[:OUTPUT_LENGTH],
            finished_at=datetime.now(UTC),
        )
        .returning(Run.finished_at)
    )
    finished_at = (await session.execute(statement)).scalar_one()
    assert finished_at is not None  # noqa: S101 - the update sets it
    return finished_at


async def _run_script(session: AsyncSession, routine: Routine | None, name: str) -> Outcome:
    if routine is None:
        return Outcome(result=RunResult.FAILED, output=f"The routine {name} is no longer in Jess")
    try:
        async with session.begin_nested():
            return await routine.script(session)
    except Exception as error:  # noqa: BLE001 - any error of a script is its run's failure
        return Outcome(result=RunResult.FAILED, output=f"{type(error).__name__}: {error}")


async def _move_wake(session: AsyncSession, run: Run, routine: Routine | None, after: datetime) -> None:
    """The wake the run was claimed from, at the routine's next time; gone when there is none."""
    wake = await session.get(Wake, run.wake_id, with_for_update=True)
    if wake is None or wake.run_id != run.id:
        return  # the routine was turned off meanwhile, and its wake went with it
    due_at = routine.next_time(after) if routine else None
    if due_at is not None and due_at <= after:
        get_logger().warning("A routine's next time is not after its run: it stops", routine=run.routine)
        due_at = None
    if due_at is None:
        await session.execute(delete(Wake).where(Wake.id == wake.id))
    else:
        await session.execute(update(Wake).where(Wake.id == wake.id).values(due_at=due_at, run_id=None))


@job(name="runs.run")
async def run_routine(session: AsyncSession, run_id: str) -> None:
    """Run a routine's script once, for the run its claim or test-fire recorded."""
    statement = select(Run).where(Run.id == UUID(run_id)).with_for_update()
    run = (await session.execute(statement)).scalar_one_or_none()
    if run is None or run.status != "running":
        return  # marked interrupted already: its wake is due again
    routine = ROUTINES.get(run.routine)
    outcome = await _run_script(session, routine, run.routine)
    finished_at = await record_outcome(session, run.id, outcome)
    if run.trigger == "wake":
        await _move_wake(session, run, routine, finished_at)
    elif outcome.result is not RunResult.FAILED and routine and not await is_on(session, run.routine):
        await execute(session, TurnOnRoutine(name=run.routine, run_id=run.id), actor=Actor.JESS)
