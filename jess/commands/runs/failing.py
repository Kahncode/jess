"""What the Inbox shows beside a routine's failure card (voice: Failures): since when, how often, the next try, why."""

from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.beside import FailureBeside
from jess.commands.runs.policy import failed_in_a_row
from jess.commands.runs.registry import RunResult
from jess.db.time_models import Routine as RoutineRow
from jess.db.time_models import Run, Wake


async def next_try(session: AsyncSession, routine: str) -> datetime | None:
    """When the routine runs next; None while it runs, or with no next time."""
    statement = (
        select(Wake.due_at)
        .join(RoutineRow, RoutineRow.id == Wake.routine_id)
        .where(RoutineRow.name == routine, Wake.run_id.is_(None))
    )
    return (await session.execute(statement)).scalar_one_or_none()


async def last_failure(session: AsyncSession, routine: str, signature: str) -> Run:
    """The routine's last failed run of this signature: there is one."""
    statement = (
        select(Run)
        .where(Run.routine == routine, Run.result == RunResult.FAILED.value, Run.signature == signature)
        .order_by(Run.started_at.desc(), Run.id.desc())
        .limit(1)
    )
    return (await session.execute(statement)).scalar_one()


async def last_worked(session: AsyncSession, routine: str) -> datetime | None:
    """When the routine's last run that did all it had to started; None when none did."""
    worked = (RunResult.DELIVER.value, RunResult.SILENT.value)
    statement = select(func.max(Run.started_at)).where(Run.routine == routine, Run.result.in_(worked))
    return (await session.execute(statement)).scalar_one_or_none()


async def failure_beside(session: AsyncSession, routine: str, signature: str) -> FailureBeside | None:
    """The failure going on, of this signature; None once it ended."""
    streak = await failed_in_a_row(session, routine, signature)
    if streak is None:
        return None
    last = await last_failure(session, routine, signature)
    return FailureBeside(
        since=streak.first_at,
        tries=streak.count,
        last_at=last.started_at,
        next_at=await next_try(session, routine),
        last_worked_at=await last_worked(session, routine),
        work=(last.output or "").strip() or None,
    )
