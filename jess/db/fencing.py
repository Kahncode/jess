"""
Turn fencing (tech §1.5): a run writes only while its lease holds and its fence token is the current one.

A transaction opened for a run carries its `Fence`. The command layer checks it before each command, and
`Database.transaction` once more before the commit, holding the run's row: a Stop then waits for that commit, or comes
first and the whole transaction is refused. So nothing a run writes lands after its token was invalidated.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

_KEY = "jess.fence"
_CURRENT = """
    SELECT 1 FROM runs WHERE id = :run_id AND status = 'running' AND fence_token = :token
        AND (lease_expires_at > clock_timestamp() OR (lease_expires_at IS NULL AND kind = 'script'))
"""
_WROTE = text("SELECT pg_current_xact_id_if_assigned() IS NOT NULL")


class RunStoppedError(Exception):
    """The run was stopped, or its lease expired: nothing more it does is taken."""

    def __init__(self) -> None:
        super().__init__("This run was stopped, or its lease expired")


@dataclass(frozen=True)
class Fence:
    """The run a transaction is for, and its token."""

    run_id: UUID
    token: int
    # The one change set its commands write to, undone together; None: each has its own, as a script's
    change_set_id: UUID | None = None
    # The only commands it may run, by name; None: any, for a script, which is code
    commands: frozenset[str] | None = None


def fence_of(session: AsyncSession) -> Fence | None:
    return session.info.get(_KEY)


@contextmanager
def fenced(session: AsyncSession, fence: Fence | None) -> Iterator[None]:
    """What the block writes is this run's."""
    before = session.info.get(_KEY)
    session.info[_KEY] = fence
    try:
        yield
    finally:
        session.info[_KEY] = before


async def check_fence(session: AsyncSession, *, hold: bool = False) -> None:
    """
    Raise `RunStoppedError` once the token of the session's run isn't current. Nothing to check outside a run.

    `hold`: until the transaction ends, the token stays current. For the last moment before a commit: a Stop waits.
    """
    if (fence := fence_of(session)) is None:
        return
    query = text(_CURRENT + (" FOR SHARE" if hold else ""))
    found = await session.execute(query, {"run_id": fence.run_id, "token": fence.token})
    if found.first() is None:
        raise RunStoppedError


async def check_before_commit(session: AsyncSession) -> None:
    """A transaction that only read has nothing to refuse, and holds nothing."""
    if fence_of(session) is not None and (await session.execute(_WROTE)).scalar_one():
        await check_fence(session, hold=True)
