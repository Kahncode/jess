"""Queueing a source to be read: one run at a time, tried again while it can't be, and never left with nobody on it."""

import asyncio
from dataclasses import dataclass
from datetime import timedelta
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.views import database_now
from jess.commands.layer import CommandError
from jess.commands.runs.leases import NewRun, RunKind
from jess.commands.runs.policy import BACKOFF
from jess.commands.sources.files import Copies, DamagedCopyError, NoSourcesFolderError
from jess.commands.sources.views import SourceState, SourceView, find_source, get_source, view
from jess.db.source_models import SourceRow
from jess.db.time_models import Run
from jess.jobs import Priority, defer, defer_at, job
from shared.core.logging import get_logger

# How often a source is looked at again while its run goes on: one cut short, as by a restart, is taken over then
LOOK_AGAIN = timedelta(minutes=10)
TO_READ = frozenset({SourceState.WAITING, SourceState.FAILED, SourceState.TO_CHECK})


@dataclass(frozen=True)
class Failure:
    code: str
    why: str
    # Trying again by itself may help
    again: bool = True


class CantReadError(Exception):
    def __init__(self, failure: Failure) -> None:
        super().__init__(failure.code)
        self.failure = failure


LOST = Failure("file_missing", "The file is gone", again=False)
STOPPED = Failure("stopped", "You stopped me before I read this", again=False)


class NothingToReadError(CommandError):
    code = "nothing_to_try"

    def __init__(self) -> None:
        super().__init__("There is nothing to try again: I'm on it, or it is done")


@job(name="sources.read", priority=Priority.CHAT)
async def start_reading(session: AsyncSession, source_id: str) -> None:
    """Copy its file to the backups, then queue its run. Does nothing for one that is gone, read, or not due yet."""
    from jess.commands.runs.agents import queue_run  # noqa: PLC0415 - it uses the commands
    from jess.commands.sources.reading_run import read_file  # noqa: PLC0415

    source = await find_source(session, UUID(source_id), lock=True)
    if source is None or source.state not in TO_READ or source.sha256 is None:
        return
    now = await database_now(session)
    if source.failure is not None and (source.next_try_at is None or source.next_try_at > now):
        return
    status = (await session.execute(select(Run.status).where(Run.id == source.run_id))).scalar_one_or_none()
    if status == "running":
        await defer_at(session, now + LOOK_AGAIN, start_reading, source_id=source_id)
        return
    if status == "stopped" and source.failure is None:
        await cant_read(session, source.id, STOPPED)
        return
    await _copy(source.sha256)
    # The reader (tech §1.3): no tools, and someone else's words from the start
    run_id = await queue_run(session, read_file, NewRun(RunKind.MODEL, "background", tainted=True))
    await session.execute(update(SourceRow).where(SourceRow.id == source.id).values(run_id=run_id))
    await defer_at(session, now + LOOK_AGAIN, start_reading, source_id=source_id)


async def _copy(sha256: str) -> None:
    """At once, so that a backup of this hour has it. One that can't be made is tried again each night, and says so."""
    try:
        if (copies := Copies.configured()) is not None:
            await asyncio.to_thread(copies.keep, sha256)
    except (OSError, DamagedCopyError, NoSourcesFolderError) as error:
        get_logger().warning("A file could not be copied to the backups", error=type(error).__name__)


async def cant_read(session: AsyncSession, source_id: UUID, failure: Failure) -> None:
    """It says why, and is tried again by itself with the backoff of runs, then every hour, when that may help."""
    source = await find_source(session, source_id, lock=True)
    if source is None or source.state not in TO_READ:
        return
    next_try = None
    if failure.again:
        next_try = await database_now(session) + BACKOFF[min(source.tries, len(BACKOFF) - 1)]
        await defer_at(session, next_try, start_reading, source_id=str(source_id))
    # Its text is there already: only the check is left
    state = SourceState.TO_CHECK if source.state == SourceState.TO_CHECK else SourceState.FAILED
    values = {"failure": failure.code, "why": failure.why, "tries": source.tries + 1, "next_try_at": next_try}
    # The run is over: this one isn't stopped, nor at work
    await session.execute(update(SourceRow).where(SourceRow.id == source_id).values(state=state, run_id=None, **values))


async def try_now(session: AsyncSession, source_id: UUID) -> SourceView:
    """Read now what failed to be, rather than at its next time."""
    source = await get_source(session, source_id, lock=True)
    if source.failure is None or source.state not in TO_READ:
        raise NothingToReadError
    state = SourceState.TO_CHECK if source.state == SourceState.TO_CHECK else SourceState.WAITING
    values = {"state": state, "failure": None, "why": None, "tries": 0, "next_try_at": None, "run_id": None}
    await session.execute(update(SourceRow).where(SourceRow.id == source_id).values(**values))
    await defer(session, start_reading, source_id=str(source_id))
    return view(await get_source(session, source_id))
