"""What a run that another started may never do (tech §1.4), whatever it is granted."""

from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import pytest

from jess.agents.researcher import research
from jess.agents.sub_runs import SubRunRefusedError
from jess.commands import COMMANDS, Actor, execute
from jess.commands.layer import NotForRunsError
from jess.commands.runs.leases import NEVER_IN_A_SUB_RUN, NewRun, RunKind, hold, open_run
from jess.db.database import Database
from jess.jobs import Work
from jess.tools.executor import call_tool
from jess.tools.registry import RUN_COMMANDS, SUB_RUNS, TOOLS
from tests.agent_run import agent_run
from tests.model_desk import ModelDesk, model_desk


@pytest.fixture
async def desk(database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[ModelDesk]:
    async with model_desk(database, user_id, tmp_path) as desk:
        yield desk


async def test_a_sub_run_cannot_start_another_ask_you_or_cause_an_effect(desk: ModelDesk) -> None:
    """Given every tool there is and every command a run may have, as if a grant was wrong."""
    work = Work(desk.database, desk.user)
    async with agent_run(work, desk.secrets) as parent:
        async with work.transaction() as session:
            new = NewRun(RunKind.AGENT, "run", TOOLS.keys(), parent_run_id=parent.id)
            run_id = await open_run(session, new)
        async with hold(work, desk.secrets, run_id) as held:
            with pytest.raises(SubRunRefusedError):
                await research(held, "What is the time?", lambda: held.expires_at)
            for name, tool in TOOLS.items():
                if not tool.given_to & SUB_RUNS:
                    assert (await call_tool(held, name, {})).content["error"] == "not_granted", name
            for name in NEVER_IN_A_SUB_RUN:
                async with work.transaction() as session:
                    command = await COMMANDS[name].example(session)
                with pytest.raises(NotForRunsError):
                    async with held.work(RUN_COMMANDS).transaction() as session:
                        await execute(session, command, actor=Actor.JESS)
    for name in ("web_research", "ask_user", "web_download", "event_move", "mail_write", "routines_propose"):
        assert not TOOLS[name].given_to & SUB_RUNS
    assert desk.outside.calls == []
