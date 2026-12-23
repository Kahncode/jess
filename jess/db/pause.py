"""
The update pause (tech §1.10, D40): the host updater drains Jess, then makes it read-only, and only it lifts the pause.

The state is one row of `update_pause`, so it survives restarts; Jess never changes it on its own, startup included.

- `none`: Jess works as usual.
- `draining`: the worker starts no job and claims no wake; the running ones finish, queued ones wait. Requests still
  write.
- `read_only`: as draining, and every transaction is read-only, so any write, a queued job included, is refused.

Two advisory locks make a change exact. Each job fetch and each claim of wakes holds the job-starts lock shared, and
each transaction the writes lock shared; changing the state takes the lock it tightens exclusively, so it waits for the
fetches, claims or transactions under way, and every one after it sees the new state.
"""

from datetime import datetime
from enum import StrEnum

import psycopg
from psycopg import errors
from psycopg.rows import tuple_row
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

# Jess's advisory locks are (class, key) pairs under this class: "JESS" in ASCII
_LOCK_CLASS = 0x4A455353
_JOB_STARTS_KEY = 1
_WRITES_KEY = 2
_READ_STATE = "SELECT state FROM update_pause"


class PauseState(StrEnum):
    NONE = "none"
    DRAINING = "draining"
    READ_ONLY = "read_only"


# From the loosest to the strictest: draining never loosens a read-only pause
_STRICTNESS = [PauseState.NONE, PauseState.DRAINING, PauseState.READ_ONLY]


class JessIsUpdatingError(Exception):
    """A write refused because Jess is read-only during an update."""

    def __init__(self) -> None:
        super().__init__("I'm updating and accept no changes, back shortly")


def _lock(key: int, *, shared: bool) -> str:
    function = "pg_advisory_xact_lock_shared" if shared else "pg_advisory_xact_lock"
    return f"SELECT {function}({_LOCK_CLASS}, {key})"


async def apply_pause(session: AsyncSession) -> PauseState:
    """At the start of a transaction: make it read-only while Jess is. Holds the writes lock until it ends."""
    # Two statements: the state is read with a snapshot taken once the lock is held
    await session.execute(text(_lock(_WRITES_KEY, shared=True)))
    state = PauseState((await session.execute(text(_READ_STATE))).scalar_one())
    if state is PauseState.READ_ONLY:
        await session.execute(text("SET TRANSACTION READ ONLY"))
    return state


async def is_read_only(session: AsyncSession) -> bool:
    """Whether this transaction can't write, because Jess is read-only during an update."""
    return (await session.execute(text("SHOW transaction_read_only"))).scalar_one() == "on"


async def refuse_while_read_only(session: AsyncSession) -> None:
    """Before a change outside the database, which PostgreSQL can't refuse: raise during an update."""
    if await is_read_only(session):
        raise JessIsUpdatingError


async def wakes_may_be_claimed(session: AsyncSession) -> bool:
    """
    At the start of the worker's claim transaction, opened with `ignore_pause`: whether a wake may be claimed.

    A claim starts work, as a job fetch does: it holds the job-starts lock shared, then applies the pause as every
    transaction does, in the order `set_pause` takes them, so a pause waits for the claim under way.
    """
    await session.execute(text(_lock(_JOB_STARTS_KEY, shared=True)))
    return await apply_pause(session) is PauseState.NONE


async def jobs_may_start(connection: psycopg.AsyncConnection) -> bool:
    """In the worker's fetch transaction: whether a job may start. Holds the job-starts lock until it ends."""
    async with connection.cursor(row_factory=tuple_row) as cursor:
        await cursor.execute(_lock(_JOB_STARTS_KEY, shared=True).encode())
        await cursor.execute(_READ_STATE.encode())
        row = await cursor.fetchone()
    if row is None:
        msg = "update_pause has no row: the migrations have not run"
        raise RuntimeError(msg)
    return PauseState(row[0]) is PauseState.NONE


def refused_as_read_only(error: BaseException) -> bool:
    """Whether PostgreSQL refused a write because the transaction is read-only, however the error was wrapped."""
    cause: BaseException | None = error
    for _ in range(10):  # SQLAlchemy and procrastinate each wrap the driver's error once
        if cause is None:
            return False
        if isinstance(cause, errors.ReadOnlySqlTransaction):
            return True
        cause = cause.__cause__ or cause.__context__
    return False


async def read_pause(session: AsyncSession) -> tuple[PauseState, datetime]:
    row = (await session.execute(text("SELECT state, changed_at FROM update_pause"))).one()
    return PauseState(row.state), row.changed_at


async def set_pause(session: AsyncSession, target: PauseState, *, only_tighten: bool = False) -> PauseState:
    """
    Change the pause, in a transaction exempt from it, and return the state now.

    With `only_tighten`, a stricter state stays. Tightening waits for the job fetches, then the transactions, under way.
    """
    current = PauseState((await session.execute(text(f"{_READ_STATE} FOR UPDATE"))).scalar_one())
    if only_tighten and _STRICTNESS.index(target) <= _STRICTNESS.index(current):
        return current
    if target == current:
        return current
    # Always in this order, job starts before writes, so two changes never wait on each other
    if current is PauseState.NONE:
        await session.execute(text(_lock(_JOB_STARTS_KEY, shared=False)))
    if target is PauseState.READ_ONLY:
        await session.execute(text(_lock(_WRITES_KEY, shared=False)))
    await session.execute(text("UPDATE update_pause SET state = :state, changed_at = now()"), {"state": target.value})
    if target is PauseState.NONE:
        # The worker's loop claims the wakes that came due meanwhile at once (`jess.worker.wakes`)
        await session.execute(text("NOTIFY jess_wakes"))
    return target


async def running_jobs(session: AsyncSession) -> int:
    result = await session.execute(text("SELECT count(*) FROM procrastinate_jobs WHERE status = 'doing'"))
    return result.scalar_one()


async def interrupt_running_jobs(session: AsyncSession) -> int:
    """
    Ask the worker to cancel every running job, and return how many.

    Each one's transaction rolls back and it ends `aborted`, Jess's "interrupted": procrastinate never reruns it.
    """
    result = await session.execute(
        text("SELECT procrastinate_cancel_job_v1(id, true, false) FROM procrastinate_jobs WHERE status = 'doing'")
    )
    return len(result.all())
