"""
A run's job (tech §3.1): the preflight, the skip when nothing changed, the script, its result, and its wake moved on.

All in the job's transaction: the script's writes commit with its result, or not at all. A script that raises rolls
its own writes back and ends `failed`, with the error as its output. A job cut short (an update's interrupt, a worker
stopped) records nothing: its run stays running until the worker's loop marks it interrupted
(`jess.commands.runs.starting`). One you stopped (`jess.commands.runs.stopping`) finds, when it would record its result,
that its run isn't running any more: all it wrote is rolled back.

A run from its wake that is blocked or skipped waits for the routine's next time; one that failed is retried with
backoff (`jess.commands.runs.policy`). What it then raises or closes in the Inbox is `jess.commands.runs.alerts`'.
"""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, execute
from jess.commands.runs.alerts import after_blocked, after_run
from jess.commands.runs.holds import Holds, holds_of
from jess.commands.runs.policy import (
    failed_in_a_row,
    next_due,
    preflight,
    signature,
    sources_digest,
    unchanged_since_it_worked,
)
from jess.commands.runs.registry import Outcome, Routine, RunResult, routine_named
from jess.commands.runs.routines import TurnOnRoutine, is_on
from jess.db.fencing import Fence, RunStoppedError, fenced
from jess.db.time_models import OUTPUT_LENGTH, Run, Wake
from jess.jobs import job
from shared.core.logging import get_logger

# Until the transaction ends, the run is this job's: the worker's loop never calls it interrupted
HOLD_RUN = text("SELECT pg_advisory_xact_lock(hashtextextended('run:' || :run_id, 0))")


async def _finish(session: AsyncSession, run_id: UUID, **values: Any) -> Run:  # noqa: ANN401 - the run's columns
    values["output"] = values["output"][:OUTPUT_LENGTH]
    statement = (
        update(Run)
        .where(Run.id == run_id, Run.status == "running")
        .values(**values, finished_at=datetime.now(UTC))
        .returning(Run)
        .execution_options(populate_existing=True)
    )
    if (run := (await session.execute(statement)).scalar_one_or_none()) is None:
        raise RunStoppedError
    return run


async def record_outcome(
    session: AsyncSession, run_id: UUID, outcome: Outcome, digest: str | None = None, *, problem: str | None = None
) -> Run:
    """
    Record how the run ended, once, with the markers of its routine's sources it ran with.

    `problem`: what its failure is an instance of, when its output doesn't tell.
    """
    failed = outcome.result is RunResult.FAILED
    return await _finish(
        session,
        run_id,
        status="finished",
        result=outcome.result.value,
        output=outcome.output,
        signature=signature(problem or outcome.output) if failed else None,
        sources_digest=digest,
    )


async def _run_script(session: AsyncSession, run: Run, routine: Routine) -> Outcome:
    try:
        with fenced(session, Fence(run.id, run.fence_token)):
            async with session.begin_nested():
                return await routine.script(session)
    except RunStoppedError:
        raise
    except Exception as error:  # noqa: BLE001 - any error of a script is its run's failure
        return Outcome(result=RunResult.FAILED, output=f"{type(error).__name__}: {error}")


async def move_wake(session: AsyncSession, run: Run, routine: Routine | None) -> datetime | None:
    """The wake the run was claimed from, at the routine's next time or retry; gone when there is none. Return it."""
    wake = await session.get(Wake, run.wake_id, with_for_update=True)
    if wake is None or wake.run_id != run.id:
        return None  # the routine was turned off meanwhile, and its wake went with it
    after = run.finished_at
    assert after is not None  # noqa: S101 - the run is finished
    failures = 0
    if run.result == RunResult.FAILED.value and (streak := await failed_in_a_row(session, run.of_routine)):
        failures = streak.count
    holds = await holds_of(session, wake.routine_id) if wake.routine_id else Holds()
    due_at = holds.place(next_due(routine, failures=failures, after=after, since=holds.natural(wake.due_at)))
    if due_at is not None and due_at <= after:
        get_logger().warning("A routine's next time is not after its run: it stops", routine=run.of_routine)
        due_at = None
    if due_at is None:
        await session.execute(delete(Wake).where(Wake.id == wake.id))
    else:
        await session.execute(update(Wake).where(Wake.id == wake.id).values(due_at=due_at, run_id=None))
    return due_at


async def _run(session: AsyncSession, run: Run, routine: Routine | None) -> tuple[Run, list[str]]:
    """Run it past the preflight and the skip, and record how it ended. Return it, with what it missed."""
    from jess.commands.skills.asking import ask_first  # noqa: PLC0415 - which uses the routines' cards

    if missing := await preflight(session, routine):
        return await _finish(session, run.id, status="blocked", output=f"Missing: {', '.join(missing)}"), missing
    assert routine is not None  # noqa: S101 - the preflight checks it
    if run.trigger == "wake" and (asked := await ask_first(session, run)) is not None:
        return await _finish(session, run.id, status="blocked", output=asked), []
    digest = await sources_digest(session, routine)
    if run.trigger == "wake" and await unchanged_since_it_worked(session, run, digest):
        output = "Skipped: nothing it reads changed since its last run"
        return await _finish(session, run.id, status="skipped", output=output, sources_digest=digest), []
    # A routine with its own failure card has one problem, whatever its output says
    problem = routine.name if routine.failure_card else None
    return await record_outcome(session, run.id, await _run_script(session, run, routine), digest, problem=problem), []


@job(name="runs.run")
async def run_routine(session: AsyncSession, run_id: str) -> None:
    """Run a routine's script once, for the run its claim or test-fire recorded."""
    # Not a lock on the row, which a Stop writes to
    await session.execute(HOLD_RUN, {"run_id": run_id})
    run = (await session.execute(select(Run).where(Run.id == UUID(run_id)))).scalar_one_or_none()
    if run is None or run.status != "running":
        return  # marked interrupted already: its wake is due again
    routine = await routine_named(session, run.of_routine)
    run, missing = await _run(session, run, routine)
    if run.trigger == "wake":
        due_at = await move_wake(session, run, routine)
        if missing:
            await after_blocked(session, run, missing, due_at)
        elif run.status == "finished":
            await after_run(session, run, due_at)
    elif run.result not in {None, RunResult.FAILED.value} and routine and not await is_on(session, run.of_routine):
        if routine.after_try is not None:
            await routine.after_try(session, run.id)
        else:
            await execute(session, TurnOnRoutine(name=run.of_routine, run_id=run.id), actor=Actor.JESS)
