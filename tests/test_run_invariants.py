"""
The rules no run may break, whatever its prompt or its tools (tech §1.17), one test each, named after its rule.

The others are where what they guard is tested, listed in docs/as-built/runs.md.
"""

from uuid import UUID

import pytest

from jess.commands import COMMANDS, Actor, execute
from jess.commands.agreement.working import SaveWorking
from jess.commands.costs.limits import SetLimit
from jess.commands.layer import NotForRunsError
from jess.commands.secrets.client import SecretsClient
from jess.commands.undo import undo
from jess.db.database import Database
from jess.jobs import Work
from jess.settings import SecretsSettings
from jess.tools.registry import RUN_COMMANDS, TOOLS
from tests.agent_run import agent_run
from tests.test_run_grants import yours


@pytest.fixture
def work(database: Database, user_id: UUID) -> Work:
    return Work(database, user_id)


async def refused(work: Work, *names: str) -> None:
    """Each command, tried by a routine's run whose tool names every command a run may ever have."""
    assert names
    for name in names:
        async with work.transaction() as session:
            command = await COMMANDS[name].example(session)
        before = await yours(work)
        async with agent_run(work, SecretsClient(SecretsSettings()), "test_fire") as held:
            with pytest.raises(NotForRunsError):
                async with held.work(RUN_COMMANDS).transaction() as session:
                    await execute(session, command, actor=Actor.JESS)
        assert await yours(work) == before, name


async def undo_refused(work: Work, change_set_id: UUID | None) -> None:
    """What you changed, taken back by a run."""
    assert change_set_id is not None
    before = await yours(work)
    async with agent_run(work, SecretsClient(SecretsSettings())) as held:
        with pytest.raises(NotForRunsError):
            async with held.work(RUN_COMMANDS).transaction() as session:
                await undo(session, change_set_id, actor=Actor.JESS)
    assert await yours(work) == before


async def test_a_run_cannot_raise_its_budget_or_resume_what_the_budget_stopped(work: Work) -> None:
    """That one stopped makes no call again is in test_background_agents.py."""
    await refused(work, "costs.set_limit", "costs.raise_limit", "decisions.answer", "runs.use_answer")

    async with work.transaction() as session:
        limited = await execute(session, await SetLimit.example(session), actor=Actor.YOU)
    await undo_refused(work, limited.change_set_id)


async def test_a_run_cannot_change_its_routines_model_schedule_or_tools(work: Work) -> None:
    names = [name for name in COMMANDS if name.startswith(("models.", "routines."))]
    await refused(work, *names)

    # Its tools are those of its kind, from code: no tool changes them, and what a run holds can't be added to
    assert not [name for name in TOOLS if name.startswith(("routines_", "models_", "grants_"))]


async def test_a_run_cannot_write_how_to_work_with_you(work: Work) -> None:
    async with work.transaction() as session:
        said = SaveWorking(together="Never book a Friday.", judging="", base_revision_id=None)
        saved = await execute(session, said, actor=Actor.YOU)
    await undo_refused(work, saved.change_set_id)

    await refused(work, *[name for name in COMMANDS if name.startswith("agreement.")])
