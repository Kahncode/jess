"""Turning a backup's routine on without anyone asking: it is tried until it works once, which turns it on."""

from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.runs.registry import Routine, RunResult
from jess.commands.runs.starting import try_routine
from jess.db.time_models import Run

# Between two first tries, while none worked
TRY_AGAIN = timedelta(minutes=5)


async def try_first(session: AsyncSession, routine: Routine, now: datetime) -> bool:
    """
    Try the routine if it never worked, which turns it on once it does. Return whether it worked already.

    Turned off afterwards, it stays off: only a routine that never worked is tried.
    """
    tries = select(
        func.count().filter(Run.result.is_not(None), Run.result != RunResult.FAILED.value),
        func.count().filter(Run.status == "running"),
        func.max(Run.started_at),
    ).where(Run.routine == routine.name)
    worked, running, last = (await session.execute(tries)).one()
    if worked:
        return True
    if not running and (last is None or last <= now - TRY_AGAIN):
        await try_routine(session, routine.name)
    return False
