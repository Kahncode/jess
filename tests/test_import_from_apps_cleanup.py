"""What came over from an app you connected, cleaned up there with your yes (features §4b)."""

import sys
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text

from jess.commands.effects import doing
from jess.commands.layer import Actor, ChangeSetRow, recording
from jess.commands.runs.leases import NewRun, RunKind, finish, hold, open_run
from jess.commands.runs.registry import Outcome, RunResult
from jess.db.database import Database
from jess.jobs import Work
from jess.settings import DataSettings
from jess.tools.executor import Answered, call_tool
from jess.tools.grants import grants_for
from tests.app_import_desk import AppImport, app_import_desk
from tests.brain_desk import data_folder
from tests.conftest import ScratchDatabase
from tests.invented_apps import READS_TASKS, TaskApp

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="files are read on Linux only")
APPROVE = "effects.approve"


@pytest.fixture
async def desk(
    migrated_database: ScratchDatabase,
    database: Database,
    user_id: UUID,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[AppImport]:
    data = DataSettings(root=data_folder(tmp_path / "dätä of"))
    settings = migrated_database.settings().model_copy(update={"data": data})
    app = TaskApp()
    app.fill(6)
    async with app_import_desk(settings, database, user_id, tmp_path, monkeypatch, app) as desk:
        monkeypatch.setattr(doing, "SecretsClient", lambda _: desk.importing.desk.desk.secrets)
        desk.scripts = [(READS_TASKS, '"""Its tests."""\n')]
        desk.parts, desk.tables = {("tasks.json",): "tasks"}, {"tasks.json": {"title": "name", "due": "when"}}
        yield desk


async def clean_up(desk: AppImport, import_id: str) -> Answered:
    """As a turn of the import's chat asks."""
    inner = desk.importing.desk.desk
    work = Work(inner.database, inner.user)
    async with work.transaction() as session:
        grants = grants_for(RunKind.AGENT, "chat")
        run_id = await open_run(session, NewRun(RunKind.AGENT, "chat", grants, chat_id=UUID(desk.importing.chat)))
    asked = {"import_id": import_id, "tool": "archive_task", "arguments": {"task_id": "{id}"}}
    async with hold(work, inner.secrets, run_id) as held:
        answered = await call_tool(held, "import_clean_up", asked)
        await finish(held, Outcome(result=RunResult.DELIVER))
        return answered


async def keep_all_but(desk: AppImport, skipped: str) -> None:
    (card,) = await desk.cards()
    for thing in (await desk.part(card))["things"]:
        if thing["becomes"]["title"] == skipped:
            done = await desk.write("PUT", f"/api/imports/things/{thing['id']}/skipped", {"skipped": True})
            assert done.is_success, done.text
    await desk.answer(card)


async def later(desk: AppImport, statement: str) -> None:
    inner = desk.importing.desk.desk
    async with (
        inner.database.transaction(user_id=inner.user) as session,
        recording(session, ChangeSetRow(Actor.SYSTEM, "Later")),
    ):
        await session.execute(text(statement))


async def say_yes(desk: AppImport, card: dict[str, Any]) -> None:
    body = {"version": card["version"], "answer": {"template": "approve", "approved": True}}
    done = await desk.write("POST", f"/api/decisions/{card['id']}/answer", body)
    assert done.is_success, done.text
    # Undo is no longer offered
    run = desk.importing.desk.run
    await later(desk, "UPDATE effects SET not_before = now() - interval '1 second'")
    await run("UPDATE procrastinate_jobs SET scheduled_at = now() WHERE status = 'todo' AND scheduled_at > now()")
    await desk.work()


async def test_one_yes_archives_what_was_kept_and_nothing_else(desk: AppImport) -> None:
    app: Any = desk.app
    import_id = await desk.ask()
    # Its parts still wait for an answer
    early = await clean_up(desk, import_id)
    assert (early.status, early.content["error"]) == ("refused", "cant_clean_up")
    await keep_all_but(desk, "Task number 2")
    (offered,) = await desk.cards("imports.cleanup")
    await desk.answer(offered)

    asked = await clean_up(desk, import_id)
    assert asked.content["state"] == "asked", asked.content
    assert app.archived == []
    (card,) = await desk.cards(APPROVE)
    assert card["payload"]["title"] == "Archive task: 5 things in Tidy"
    assert "- Task number 3 (1003)" in card["payload"]["quoted"]
    assert "Task number 2" not in card["payload"]["quoted"]
    assert card["payload"]["tick"] is None
    # You removed one from Jess since: it stays there
    await later(desk, "DELETE FROM items WHERE title = 'Task number 4'")
    await say_yes(desk, card)
    assert app.archived == [1000, 1001, 1003, 1005]
    assert "done for 4 of 5 things. I left 1 alone" in (await desk.said())[-1]
    again = await clean_up(desk, import_id)
    assert again.content["error"] == "cant_clean_up"


async def test_what_the_app_refuses_is_said_and_can_be_asked_again(desk: AppImport) -> None:
    app: Any = desk.app
    import_id = await desk.ask()
    await keep_all_but(desk, "")
    (offered,) = await desk.cards("imports.cleanup")
    await desk.answer(offered)
    await clean_up(desk, import_id)
    app.refusals = ["Not now", "HTTP 429"]
    await say_yes(desk, (await desk.cards(APPROVE))[0])
    assert app.archived == [1002, 1003, 1004, 1005]
    assert "done for 4 of 6 things. Tidy refused 2." in (await desk.said())[-1]
    open_task = "SELECT status FROM items WHERE title = 'Clean up Tidy'"
    assert (await desk.importing.desk.run(open_task)).scalar_one() == "not_started"
    await clean_up(desk, import_id)
    await say_yes(desk, (await desk.cards(APPROVE))[0])
    assert len(app.archived) == 6
    # Nothing is left to clean up there, so its task is done
    assert (await desk.importing.desk.run(open_task)).scalar_one() == "done"


async def test_a_service_that_fails_halfway_leaves_what_was_done_said(desk: AppImport) -> None:
    app: Any = desk.app
    import_id = await desk.ask()
    await keep_all_but(desk, "")
    await clean_up(desk, import_id)
    app.calls.clear()
    app.breaks_at = 3
    await say_yes(desk, (await desk.cards(APPROVE))[0])
    assert app.archived == [1000, 1001, 1002]
    said = (await desk.said())[-1]
    assert "done for 2 of 6 things. One more may have been done" in said
    assert "left the other 3" in said
    assert (await desk.importing.desk.run("SELECT state FROM effects")).scalar_one() == "uncertain"
