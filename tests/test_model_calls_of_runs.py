"""A model's call of a run carries its lease: once the run is stopped, `secrets` sends nothing (tech §1.5)."""

from collections.abc import Awaitable, Callable
from pathlib import Path
from uuid import UUID

import pytest
from pydantic_ai import Agent

from jess.ai.client import ModelCalls
from jess.commands.costs.ledger import Purpose
from jess.commands.models.roles import Role
from jess.db.database import Database
from jess.db.fencing import RunStoppedError
from jess.jobs import Work
from shared.forward_contract import RevokeRun
from tests.agent_run import agent_run
from tests.model_desk import model_desk


async def _streamed(agent: Agent) -> None:
    async with agent.run_stream("Good?") as answer:
        await answer.get_output()


async def _whole(agent: Agent) -> None:
    await agent.run("Good?")


@pytest.mark.parametrize("ask", [_streamed, _whole])
async def test_a_stopped_runs_call_never_leaves_and_costs_nothing(
    database: Database, user_id: UUID, tmp_path: Path, ask: Callable[[Agent], Awaitable[None]]
) -> None:
    async with (
        model_desk(database, user_id, tmp_path) as desk,
        agent_run(Work(database, user_id), desk.secrets) as held,
    ):
        calls = ModelCalls(database, held.client)
        agent = Agent(await calls.model(user_id, Purpose(Role.CHAT, run_id=held.id)))
        await _streamed(agent)
        # `jess` still believes it runs: only `secrets` was told
        await desk.secrets.revoke_run(RevokeRun(run=held.id, token=held.fence.token))

        with pytest.raises(RunStoppedError):
            await ask(agent)

        assert len(desk.outside.calls) == 1
        before, after = await desk.entries()
        assert before.cost
        assert (after.run_id, after.cost, after.estimated) == (held.id, 0, False)
