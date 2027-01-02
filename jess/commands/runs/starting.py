"""
Starting runs (tech §3.1): claiming due wakes, test-firing a routine, and finding the runs cut short.

- Claiming a wake records its run and queues the run's job in the claim's transaction, and marks the wake as claimed
  by that run, so two workers or two passes never take it twice (`FOR UPDATE SKIP LOCKED`).
- An open occurrence's wake (`jess.db.series_models`) queues the job that brings its series up to date, and goes.
- A reminder's wake queues the job that delivers it, and goes; a condition's queues its check, and moves to the next
  (`jess.commands.reminders.delivery`, `jess.commands.conditions.polling`).
- The wake of a task you do together queues the job that opens its chat and tells you, and goes
  (`jess.commands.notifications.together`).
- A routine's wake that its pause, its space's or a skip holds is first moved past what holds it, with no run: what a
  pause skips is never caught up, and never missed (`jess.commands.runs.holds`).
- A test-fire records a run the same way, with no wake: the run turns the routine on when it works.
- A run whose job ended without recording a result (interrupted by an update, a stopped worker) is marked
  interrupted, and its wake is due again.
- A wake that came due while Jess was offline is a catch-up (§3.4, `jess.commands.runs.late`): within its late limit
  it runs once, late, for the latest of its times; past it, it is missed, and joins the one missed card
  (`jess.commands.runs.missed`). It never does both.
- The gentle restart (§3.1): at most `catch_ups_at_once` catch-ups run at once, and the wakes of routines that call a
  model start only once the worker has been up `model_wakes_after_start_seconds`. A run that ends moves its wake on,
  which wakes the loop, so a catch-up held back starts as soon as one ends.

- A routine that tells what another job is working out waits for it, a few minutes at most (`Routine.holds_back`).

The worker's loop (`jess.worker.wakes`) calls them, in a transaction under the update pause.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal, Self
from uuid import UUID

from sqlalchemy import Row, Select, delete, func, insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.conditions.polling import claim_conditions
from jess.commands.reminders.delivery import claim_reminders
from jess.commands.runs.cards import home_zone
from jess.commands.runs.holds import pass_held_routines
from jess.commands.runs.late import ALWAYS, chosen_limit, late_before, latest_time
from jess.commands.runs.missed import Missed, record_missed
from jess.commands.runs.registry import every_routine, routine_named
from jess.commands.runs.routines import NotReadyError, registered
from jess.commands.runs.running import run_routine
from jess.commands.series.occurrences import occurrence_came
from jess.db.time_models import Routine, Run, Wake
from jess.db.user import require_user
from jess.jobs import defer
from jess.settings import WorkerSettings

# The most wakes one pass claims: the loop claims again at once when it took that many
CLAIM_BATCH = 50
# Less than what makes a wake late (`jess.commands.runs.late`)
MOST_HELD_BACK = timedelta(minutes=3)

# Runs still running whose job ended, or whose worker is gone (procrastinate deletes a stalled worker's row, and its
# jobs keep `doing` with no worker), and those whose lease expired: their token is void. The job of a script still
# running holds its run (`jess.commands.runs.running`), which is then skipped
_ENDED_WITHOUT_RESULT = text("""
    UPDATE runs SET status = 'interrupted', fence_token = fence_token + 1
    WHERE id IN (
        SELECT r.id FROM runs r LEFT JOIN procrastinate_jobs j ON j.id = r.job_id
        WHERE r.status = 'running' AND (
            r.lease_expires_at <= clock_timestamp()
            OR r.job_id IS NOT NULL
                AND (j.id IS NULL OR j.status NOT IN ('todo', 'doing') OR (j.status = 'doing' AND j.worker_id IS NULL))
        ) AND pg_try_advisory_xact_lock(hashtextextended('run:' || r.id::text, 0))
        FOR UPDATE OF r SKIP LOCKED
    )
    RETURNING id
""")


@dataclass(frozen=True)
class Restart:
    """The gentle restart (tech §3.1): when the worker came up, and what it holds back after."""

    up_since: datetime
    # Before this, the wakes of routines that call a model aren't claimed
    models_from: datetime
    catch_ups_at_once: int

    @classmethod
    def of(cls, worker: WorkerSettings, up_since: datetime) -> Self:
        models_from = up_since + timedelta(seconds=worker.model_wakes_after_start_seconds)
        return cls(up_since=up_since, models_from=models_from, catch_ups_at_once=worker.catch_ups_at_once)


async def start_run(
    session: AsyncSession,
    routine: str,
    trigger: Literal["wake", "test_fire"],
    wake_id: UUID | None = None,
    late_for: datetime | None = None,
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
            late_for=late_for,
        )
    )
    return run_id


async def try_routine(session: AsyncSession, name: str) -> UUID:
    """Run a registered routine once now, whether it is on or not; a run that works turns it on. Return the run."""
    if (routine := await registered(session, name)).lacks:
        raise NotReadyError(routine.lacks)
    return await start_run(session, routine.name, "test_fire")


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


def _due_routines(now: datetime, held: Sequence[str]) -> Select[UUID, datetime, str, bool, timedelta | None]:
    return (
        select(Wake.id, Wake.due_at, Routine.name, Routine.late_limit_set, Routine.late_limit)
        .join(Routine, Routine.id == Wake.routine_id)
        .where(Wake.run_id.is_(None), Wake.due_at <= now, Routine.name.not_in(held))
        .order_by(Wake.due_at)
        .limit(CLAIM_BATCH)
        .with_for_update(of=Wake, skip_locked=True)
    )


async def _claim(session: AsyncSession, wake_id: UUID, routine: str, late_for: datetime | None = None) -> None:
    run_id = await start_run(session, routine, "wake", wake_id, late_for)
    await session.execute(update(Wake).where(Wake.id == wake_id).values(run_id=run_id))


async def _move_on(session: AsyncSession, wake_id: UUID, routine: str, now: datetime) -> None:
    """A missed wake: at the routine's next time after now, or gone when it has none."""
    registered_routine = await routine_named(session, routine)
    due_at = registered_routine.next_time(now) if registered_routine else None
    if due_at is None or due_at <= now:
        await session.execute(delete(Wake).where(Wake.id == wake_id))
    else:
        await session.execute(update(Wake).where(Wake.id == wake_id).values(due_at=due_at))


async def _held_back(session: AsyncSession, now: datetime, name: str, since: datetime) -> bool:
    """Whether the routine waits for what it tells (`Routine.holds_back`), never for long: `since` it could start."""
    if now > since + MOST_HELD_BACK or (routine := await routine_named(session, name)) is None:
        return False
    return routine.holds_back is not None and await routine.holds_back(session, now)


async def _catch_up(
    session: AsyncSession,
    now: datetime,
    late: Sequence[Row[UUID, datetime, str, bool, timedelta | None]],
    slots: int,
    up_since: datetime,
) -> int:
    """Run the late wakes within their limit, as many as there are slots, and miss the others. Return how many."""
    zone = await home_zone(session)
    missed: list[Missed] = []
    claimed = 0
    for wake_id, due_at, name, limit_set, within in late:
        routine = await routine_named(session, name)
        latest = latest_time(routine.next_time, due_at, now) if routine else due_at
        limit = chosen_limit(routine.late_limit if routine else ALWAYS, is_set=limit_set, within=within)
        deadline = limit.deadline(latest, zone)
        if deadline is not None and now > deadline:
            await _move_on(session, wake_id, name, now)
            missed.append(Missed(wake_id=wake_id, routine=name, late_for=latest))
        # Otherwise held back until a catch-up ends
        elif claimed < slots and not await _held_back(session, now, name, max(due_at, up_since)):
            await _claim(session, wake_id, name, late_for=latest)
            claimed += 1
    if missed:
        await record_missed(session, missed)
    return claimed + len(missed)


async def _catch_ups_running(session: AsyncSession) -> int:
    statement = select(func.count()).select_from(Run).where(Run.status == "running", Run.late_for.is_not(None))
    return (await session.execute(statement)).scalar_one()


async def claim_due_wakes(session: AsyncSession, now: datetime, restart: Restart) -> int:
    """
    Claim the wakes due at `now`, at most `CLAIM_BATCH` on time and as many late. Return how many it took.

    A routine's on time gets its run and its job; a late one, the same within its late limit and while there is room
    for a catch-up, or its place in the missed card past it. An occurrence's gets the job that brings its series up
    to date; a reminder's, the job that delivers it; a condition's, its check; that of a task you do together, the
    job that opens its chat.
    """
    from jess.commands.notifications.together import claim_together  # noqa: PLC0415 - it reads the routines

    await pass_held_routines(session, now, CLAIM_BATCH)
    held: list[str] = []
    if now < restart.models_from:
        held = [name for name, routine in (await every_routine(session)).items() if routine.calls_model]
    before = late_before(now, restart.up_since)
    on_time = (await session.execute(_due_routines(now, held).where(Wake.due_at >= before))).all()
    taken = 0
    for wake_id, due_at, name, _, _ in on_time:
        if not await _held_back(session, now, name, due_at):
            await _claim(session, wake_id, name)
            taken += 1
    if late := (await session.execute(_due_routines(now, held).where(Wake.due_at < before))).all():
        slots = restart.catch_ups_at_once - await _catch_ups_running(session)
        taken += await _catch_up(session, now, late, slots, restart.up_since)
    taken += await _claim_occurrences(session, now, CLAIM_BATCH)
    taken += await claim_reminders(session, now, CLAIM_BATCH)
    taken += await claim_together(session, now, CLAIM_BATCH)
    return taken + await claim_conditions(session, now, CLAIM_BATCH)


async def recover_interrupted(session: AsyncSession) -> list[UUID]:
    """Mark the runs cut short interrupted, and make their wakes due again. Return the runs."""
    interrupted = list((await session.execute(_ENDED_WITHOUT_RESULT)).scalars())
    if interrupted:
        await session.execute(update(Wake).where(Wake.run_id.in_(interrupted)).values(run_id=None))
    return interrupted


async def next_due(session: AsyncSession, now: datetime) -> datetime | None:
    """When the next wake not claimed is due, after `now`: those due already were claimed, or are held back."""
    statement = select(func.min(Wake.due_at)).where(Wake.run_id.is_(None), Wake.due_at > now)
    return (await session.execute(statement)).scalar_one()
