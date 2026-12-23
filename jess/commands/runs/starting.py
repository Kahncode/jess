"""
Starting runs (tech §3.1): claiming due wakes, test-firing a routine, and finding the runs cut short.

- Claiming a wake records its run and queues the run's job in the claim's transaction, and marks the wake as claimed
  by that run, so two workers or two passes never take it twice (`FOR UPDATE SKIP LOCKED`).
- An open occurrence's wake (`jess.db.series_models`) queues the job that brings its series up to date, and goes.
- A reminder's wake queues the job that delivers it, and goes; a condition's queues its check, and moves to the next
  (`jess.commands.reminders.delivery`, `jess.commands.conditions.polling`).
- A test-fire records a run the same way, with no wake: the run turns the routine on when it works.
- A run whose job ended without recording a result (interrupted by an update, a stopped worker) is marked
  interrupted, and its wake is due again. What a late wake then does is the late-wake rules' (§3.4).

The worker's loop (`jess.worker.wakes`) calls them, in a transaction under the update pause.
"""

import uuid
from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import delete, func, insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.conditions.polling import claim_conditions
from jess.commands.reminders.delivery import claim_reminders
from jess.commands.runs.routines import registered
from jess.commands.runs.running import run_routine
from jess.commands.series.occurrences import occurrence_came
from jess.db.time_models import Routine, Run, Wake
from jess.db.user import require_user
from jess.jobs import defer

# The most wakes one pass claims: the loop claims again at once when it took that many
CLAIM_BATCH = 50

# Runs still running whose job ended, or whose worker is gone (procrastinate deletes a stalled worker's row, and its
# jobs keep `doing` with no worker). Locked, so the job of a run still running, which holds its run, is skipped
_ENDED_WITHOUT_RESULT = text("""
    UPDATE runs SET status = 'interrupted'
    WHERE id IN (
        SELECT r.id FROM runs r LEFT JOIN procrastinate_jobs j ON j.id = r.job_id
        WHERE r.status = 'running'
            AND (j.id IS NULL OR j.status NOT IN ('todo', 'doing') OR (j.status = 'doing' AND j.worker_id IS NULL))
        FOR UPDATE OF r SKIP LOCKED
    )
    RETURNING id
""")


async def start_run(
    session: AsyncSession, routine: str, trigger: Literal["wake", "test_fire"], wake_id: UUID | None = None
) -> UUID:
    """Record a run of the routine and queue its job, in the session's transaction. Return the run's id."""
    run_id = uuid.uuid7()
    job_id = await defer(session, run_routine, run_id=str(run_id))
    await session.execute(
        insert(Run).values(
            id=run_id,
            user_id=await require_user(session),
            kind="script",
            trigger=trigger,
            routine=routine,
            wake_id=wake_id,
            job_id=job_id,
            status="running",
        )
    )
    return run_id


async def try_routine(session: AsyncSession, name: str) -> UUID:
    """Run a registered routine once now, whether it is on or not; a run that works turns it on. Return the run."""
    return await start_run(session, registered(name).name, "test_fire")


async def _claim_occurrences(session: AsyncSession, now: datetime, limit: int) -> int:
    """Claim the due wakes of open occurrences: each queues its series' pass, and goes. Return how many."""
    statement = (
        select(Wake.id, Wake.occurrence_id)
        .where(Wake.kind == "occurrence", Wake.run_id.is_(None), Wake.due_at <= now)
        .order_by(Wake.due_at)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    due = (await session.execute(statement)).all()
    for _, occurrence_id in due:
        await defer(session, occurrence_came, occurrence_id=str(occurrence_id))
    if due:
        await session.execute(delete(Wake).where(Wake.id.in_([wake_id for wake_id, _ in due])))
    return len(due)


async def claim_due_wakes(session: AsyncSession, now: datetime) -> int:
    """
    Claim the wakes due at `now`, at most `CLAIM_BATCH`. Return how many.

    A routine's gets its run and its job; an occurrence's, the job that brings its series up to date; a reminder's,
    the job that delivers it; a condition's, its check.
    """
    statement = (
        select(Wake.id, Routine.name)
        .join(Routine, Routine.id == Wake.routine_id)
        .where(Wake.run_id.is_(None), Wake.due_at <= now)
        .order_by(Wake.due_at)
        .limit(CLAIM_BATCH)
        .with_for_update(of=Wake, skip_locked=True)
    )
    due = (await session.execute(statement)).all()
    for wake_id, routine in due:
        run_id = await start_run(session, routine, "wake", wake_id)
        await session.execute(update(Wake).where(Wake.id == wake_id).values(run_id=run_id))
    claimed = len(due) + await _claim_occurrences(session, now, CLAIM_BATCH - len(due))
    claimed += await claim_reminders(session, now, CLAIM_BATCH - claimed)
    return claimed + await claim_conditions(session, now, CLAIM_BATCH - claimed)


async def recover_interrupted(session: AsyncSession) -> list[UUID]:
    """Mark the runs cut short interrupted, and make their wakes due again. Return the runs."""
    interrupted = list((await session.execute(_ENDED_WITHOUT_RESULT)).scalars())
    if interrupted:
        await session.execute(update(Wake).where(Wake.run_id.in_(interrupted)).values(run_id=None))
    return interrupted


async def next_due(session: AsyncSession) -> datetime | None:
    """When the next wake not claimed is due."""
    return (await session.execute(select(func.min(Wake.due_at)).where(Wake.run_id.is_(None)))).scalar_one()
