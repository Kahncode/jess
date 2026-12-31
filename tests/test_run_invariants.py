"""
The rules no run may break, whatever its prompt or its tools (tech §1.17), one test each, named after its rule.

The others are where what they guard is tested, listed in docs/as-built/runs.md.
"""

from uuid import UUID

import pytest

from jess.commands import COMMANDS, Actor, execute
from jess.commands.layer import NotForRunsError
from jess.commands.secrets.client import SecretsClient
from jess.db.database import Database
from jess.jobs import Work
from jess.settings import SecretsSettings
from jess.tools.registry import RUN_COMMANDS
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


async def test_a_run_cannot_raise_its_budget_or_resume_what_the_budget_stopped(work: Work) -> None:
    """That one stopped makes no call again is in test_background_agents.py."""
    await refused(work, "costs.set_limit", "costs.raise_limit", "decisions.answer", "runs.use_answer")


async def test_a_run_cannot_change_its_routines_model_schedule_or_tools(work: Work) -> None:
    """Its tools come from code alone, by its kind of run (test_run_table.py): no command changes them."""
    # What comes out of a part is kept on its page: that changes no routine
    changing = {name for name in COMMANDS if name.startswith(("models.", "routines."))} - {"routines.keep"}
    await refused(work, *sorted(changing))


async def test_a_run_cannot_write_how_to_work_with_you(work: Work) -> None:
    await refused(work, *[name for name in COMMANDS if name.startswith("agreement.")])


async def test_a_run_cannot_send_a_notification_or_change_what_may_interrupt_you(work: Work) -> None:
    """Nor can code but the gate's: an import contract (pyproject.toml). A sixth kind: test_notifications.py."""
    await refused(work, "settings.change", *[name for name in COMMANDS if name.startswith(("notifications.", "push."))])


async def test_a_run_cannot_answer_a_card_or_put_it_away(work: Work) -> None:
    """Nor a turn of the chat about it (features §9a): that it has no tool for it is in test_chat_cards.py."""
    await refused(work, "decisions.answer", "decisions.dismiss")
