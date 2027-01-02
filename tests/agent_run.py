"""An agent's run at work, as its job holds it, for a test to call tools in."""

from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import text

from jess.commands.runs.leases import HeldRun, NewRun, RunKind, hold, open_run
from jess.commands.secrets.client import SecretsClient
from jess.jobs import Work
from jess.tools.grants import grants_for

type Trigger = Literal["test_fire", "chat", "background", "run", "routine_part"]


@asynccontextmanager
async def agent_run(
    work: Work,
    client: SecretsClient,
    trigger: Trigger = "chat",
    parent: UUID | None = None,
    grants: Iterable[str] | None = None,
) -> AsyncIterator[HeldRun]:
    """`grants`: others than those of its trigger."""
    grants = grants_for(RunKind.AGENT, trigger) if grants is None else grants
    routine = "tests.agent" if trigger == "test_fire" else None
    new = NewRun(RunKind.AGENT, trigger, grants=grants, routine=routine, parent_run_id=parent)
    async with work.transaction() as session:
        run_id = await open_run(session, new)
    async with hold(work, client, run_id) as held:
        yield held


async def expire(held: HeldRun) -> None:
    """As if its process was gone for longer than the lease."""
    ended = text("UPDATE runs SET lease_expires_at = clock_timestamp() - interval '1 second' WHERE id = :id")
    async with held.record.transaction() as session:
        await session.execute(ended, {"id": held.id})


async def rows(work: Work, table: str, run_id: UUID) -> list[dict[str, Any]]:
    """The run's rows, in the order they were written."""
    async with work.transaction() as session:
        query = text(f"SELECT * FROM {table} WHERE run_id = :run_id ORDER BY id")  # noqa: S608 - the test's own table
        return [dict(row) for row in (await session.execute(query, {"run_id": run_id})).mappings()]
