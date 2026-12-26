"""
Queueing a capture to be sorted: one run at a time, tried again while it can't be, and never left with nobody on it.

Separate from the run (`sorting_run`), so that adding a capture needs neither models nor agents.
"""

from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.captures.views import CaptureState, find_capture
from jess.commands.decisions.views import database_now
from jess.commands.runs.leases import NewRun, RunKind
from jess.commands.runs.policy import BACKOFF
from jess.db.capture_models import Capture
from jess.db.time_models import Run
from jess.jobs import Priority, defer, defer_at, job

# Longer than a run waits and takes. One cut short, as by a restart, is taken over after it
HELD_FOR = timedelta(minutes=10)


@dataclass(frozen=True)
class Failure:
    code: str
    why: str
    # Trying again by itself may help
    again: bool = True


_STOPPED = Failure("stopped", "You stopped me before I sorted this", again=False)
# A card shows it, and your answer says what becomes of it (`jess.commands.captures.held`)
HELD_BACK = Failure("held_back", "This text seems to give me orders. I took nothing from it", again=False)
UNCHECKED = Failure("unchecked", "I couldn't check this text for orders to me, so I haven't read it")


async def queue_sorting(session: AsyncSession, capture_id: UUID) -> None:
    await defer(session, start_sorting, capture_id=str(capture_id))


@job(name="captures.sort", priority=Priority.CHAT)
async def start_sorting(session: AsyncSession, capture_id: str) -> None:
    """Queue its run. Does nothing for a capture that is gone, isn't to sort or due yet, or is being sorted."""
    from jess.commands.captures.sorting_run import sort_capture  # noqa: PLC0415 - it uses models, which use commands
    from jess.commands.runs.agents import queue_run  # noqa: PLC0415

    capture = await find_capture(session, UUID(capture_id), lock=True)
    if capture is None or capture.state != CaptureState.TO_SORT:
        return
    now = await database_now(session)
    if capture.working_until is not None and capture.working_until > now:
        return
    if capture.failure is not None and (capture.next_try_at is None or capture.next_try_at > now):
        return
    if capture.failure is None and await _was_stopped(session, capture.run_id):
        await cant_sort(session, capture.id, _STOPPED)
        return
    # No grants, as one call of a model has no tools. What it reads from outside taints it (tech §1.3)
    new = NewRun(RunKind.MODEL, "background", item_id=capture.item_id, tainted=capture.outside)
    run_id, until = await queue_run(session, sort_capture, new), now + HELD_FOR
    await session.execute(update(Capture).where(Capture.id == capture.id).values(run_id=run_id, working_until=until))
    await defer_at(session, until, start_sorting, capture_id=capture_id)


async def _was_stopped(session: AsyncSession, run_id: UUID | None) -> bool:
    query = select(Run.id).where(Run.id == run_id, Run.status == "stopped")
    return (await session.execute(query)).first() is not None


async def cant_sort(session: AsyncSession, capture_id: UUID, failure: Failure) -> None:
    """It says why, stays in the Inbox, and is tried again by itself with the backoff of runs, then every hour."""
    capture = await find_capture(session, capture_id, lock=True)
    if capture is None or capture.state != CaptureState.TO_SORT:
        return
    next_try = None
    if failure.again:
        next_try = await database_now(session) + BACKOFF[min(capture.tries, len(BACKOFF) - 1)]
        await defer_at(session, next_try, start_sorting, capture_id=str(capture_id))
    values = {"failure": failure.code, "why": failure.why, "tries": capture.tries + 1}
    changed = update(Capture).where(Capture.id == capture_id)
    await session.execute(changed.values(**values, next_try_at=next_try, working_until=None))
