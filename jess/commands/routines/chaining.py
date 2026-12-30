"""
The parts of a routine that take a run, one after the other (tech §3.13): each gets what those before it found.

The routine's script starts the first, and each run starts the next as it ends. One that asked you something holds the
others until your answer; one that failed doesn't; one you stopped stops them. One cut short with its process is found by
the worker's loop.
"""

from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.routines.first_run import show_first_run, show_first_runs
from jess.commands.routines.found import found_before
from jess.commands.runs.leases import NewRun, RunKind
from jess.db.routine_models import RoutineRun, RoutineRunPart
from jess.db.time_models import Run


async def start_next(session: AsyncSession, run_id: UUID) -> None:
    """Start the next part of this run of a routine, unless one before it is still at work, waits for you or was stopped."""
    from jess.commands.routines.part_run import run_part  # noqa: PLC0415 - it uses models, which use commands
    from jess.commands.runs.agents import queue_run  # noqa: PLC0415
    from jess.tools.grants import grants_for  # noqa: PLC0415 - tools use the commands

    await session.execute(select(RoutineRun.run_id).where(RoutineRun.run_id == run_id).with_for_update())
    query = (
        select(RoutineRunPart, Run)
        .outerjoin(Run, Run.id == RoutineRunPart.part_run_id)
        .where(RoutineRunPart.run_id == run_id)
        .order_by(RoutineRunPart.position)
        .execution_options(populate_existing=True)
    )
    parts = (await session.execute(query)).all()
    if any(run is not None and _holds(run) for _, run in parts):
        return
    following = next((part for part, _ in parts if part.state == "next"), None)
    if following is None:
        await show_first_run(session, run_id)
        return
    # What it is told is in its context from the start
    tainted = (await found_before(session, run_id, following.position)).untrusted
    new = NewRun(RunKind.AGENT, "routine_part", grants=grants_for(RunKind.AGENT, "routine_part"), tainted=tainted)
    values = {"state": "yours", "part_run_id": await queue_run(session, run_part, new)}
    await session.execute(update(RoutineRunPart).where(RoutineRunPart.id == following.id).values(**values))


def _holds(run: Run) -> bool:
    return run.status in {"running", "stopped"} or run.result == "needs_you"


async def go_on_after_cuts(session: AsyncSession) -> None:
    """Those whose last run ended without starting the next: its process was cut short."""
    waiting = select(RoutineRunPart.run_id).where(RoutineRunPart.state == "next").distinct()
    for run_id in (await session.execute(waiting)).scalars().all():
        await start_next(session, run_id)
    await show_first_runs(session)
