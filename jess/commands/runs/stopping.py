"""
Stop, for one run (features §9, D97): its token is void at once, and what it had not done yet is refused.

`secrets` hears of it first, so a calendar write under way ends there, and the transaction it is in with it. Then the run
is marked stopped, which waits for a commit under way: whatever is there when Stop answers is all there will be. While
`secrets` doesn't answer, the run is stopped all the same: it can send nothing through it, and its lease, which nobody
renews any more, ends by itself.

The runs it started stop with it. A routine goes on at its next time.
"""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.layer import CommandError, NotFoundError
from jess.commands.runs.events import add_event
from jess.commands.runs.registry import routine_named
from jess.commands.runs.running import move_wake
from jess.commands.secrets.client import SecretsClient
from jess.db.pause import refuse_while_read_only
from jess.db.time_models import Run
from shared.core.logging import get_logger
from shared.forward_contract import RevokeRun

_SAID = "Stopped by you"
# As an update interrupts one (`jess.db.pause`): one still queued never starts
_CANCEL = text("SELECT procrastinate_cancel_job_v1(:job_id, true, false)")


class RunNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such run")


class StoppedRun(BaseModel):
    id: UUID
    # `stopped`, or how it had ended before you pressed Stop
    status: Literal["finished", "interrupted", "skipped", "blocked", "missed", "stopped"]


async def stop_run(session: AsyncSession, client: SecretsClient, run_id: UUID) -> StoppedRun:
    """Stop the run and those it started. One that ended already stays as it is."""
    await refuse_while_read_only(session)
    for run in await _going(session, run_id):
        await _revoke(client, run)
    # Again: one it started meanwhile stops too, once the run itself no longer starts any
    await _stop(session, run_id)
    for run in await _going(session, run_id):
        await _revoke(client, run)
        await _stop(session, run.id)
    status = (await session.execute(select(Run.status).where(Run.id == run_id))).scalar_one_or_none()
    if status is None:
        raise RunNotFoundError
    return StoppedRun.model_validate({"id": run_id, "status": status})


async def stop_in(session: AsyncSession, run_id: UUID) -> None:
    """
    The same, for what your own change of a task stops, in its transaction: without `secrets`, which it can't wait for.

    An effect checks the run before it is made, and what else it may still ask of `secrets` ends with its lease.
    """
    for run in await _going(session, run_id):
        await _stop(session, run.id)


async def _going(session: AsyncSession, run_id: UUID) -> list[Run]:
    """The run and every one under it, of those still going."""
    tree = select(Run.id).where(Run.id == run_id).cte("tree", recursive=True)
    child = aliased(Run)
    tree = tree.union_all(select(child.id).join(tree, child.parent_run_id == tree.c.id))
    query = select(Run).where(Run.id.in_(select(tree.c.id)), Run.status == "running").order_by(Run.id)
    return list((await session.execute(query.execution_options(populate_existing=True))).scalars())


async def _revoke(client: SecretsClient, run: Run) -> None:
    try:
        await client.revoke_run(RevokeRun(run=run.id, token=run.fence_token))
    except CommandError as error:
        get_logger().warning("secrets could not be told that a run was stopped", run=str(run.id), error=error.code)


async def _stop(session: AsyncSession, run_id: UUID) -> None:
    stopped = (
        update(Run)
        .where(Run.id == run_id, Run.status == "running")
        .values(status="stopped", output=_SAID, finished_at=func.now(), fence_token=Run.fence_token + 1)
        .returning(Run)
        .execution_options(populate_existing=True)
    )
    if (run := (await session.execute(stopped)).scalar_one_or_none()) is None:
        return
    await add_event(session, run_id, "status", {"status": "stopped"})
    if run.job_id is not None:
        await session.execute(_CANCEL, {"job_id": run.job_id})
    if run.wake_id is not None and run.routine is not None:
        await move_wake(session, run, await routine_named(session, run.routine))
