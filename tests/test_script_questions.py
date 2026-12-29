"""
A script and what is outside its program (tech §4.2, §4.6): a question that ends its run, and one decision by a model.

An agent's job here, whose run ends at the question: your answer starts another run. In a chat: `tests/test_script_tools.py`.
"""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from uuid import UUID

import pytest
from pydantic import BaseModel
from sqlalchemy import select

from jess.agents.background import AgentTask, in_background
from jess.commands.decisions.answering import answer_card
from jess.commands.decisions.templates import ChooseAnswer
from jess.commands.models.prices import read_prices
from jess.commands.models.roles import Role
from jess.commands.runs import agents
from jess.commands.runs.agents import agent_job, queue_run
from jess.commands.runs.leases import HeldRun, NewRun, RunKind
from jess.commands.runs.parking import Parked
from jess.commands.runs.registry import Outcome, RunResult
from jess.db.database import Database
from jess.db.decision_models import Decision
from jess.jobs import Work
from jess.settings import DataSettings, JessSettings
from jess.tools.grants import grants_for
from jess.worker.main import run_worker
from tests.brain_desk import data_folder
from tests.code_desk import code_desk
from tests.conftest import ScratchDatabase
from tests.fake_openrouter import LARGE, SMALL, calls, listed
from tests.items import space
from tests.library_desk import LibraryDesk, library_desk
from tests.model_desk import ModelDesk, model_desk, reach
from tests.outside_desk import unmarked_in
from tests.script_desk import answered, keep
from tests.test_chat_steering import WHICH


class Said(BaseModel):
    said: str


@agent_job(name="tests.runs_script")
async def runs_script(held: HeldRun) -> Outcome | Parked:
    task = AgentTask(Role.CHAT, "Run it", "Go", Said, lambda each: Outcome(result=RunResult.DELIVER, output=each.said))
    return await in_background(held, task)


@dataclass
class Desk:
    library: LibraryDesk
    models: ModelDesk
    settings: JessSettings

    async def work(self) -> None:
        """Until nothing is due: a job may queue another as it ends."""
        due = "SELECT 1 FROM procrastinate_jobs WHERE status = 'todo' AND coalesce(scheduled_at <= now(), true)"
        while await self.library.rows(due):
            await run_worker(self.settings, wait=False, install_signal_handlers=False)

    async def answer(self, option: str) -> None:
        async with self.library.code.work.transaction() as session:
            card = (await session.execute(select(Decision).where(Decision.state == "open"))).scalar_one()
            await answer_card(session, self.models.secrets, card.id, card.version, ChooseAnswer(option=option))


@pytest.fixture
def settings(migrated_database: ScratchDatabase, tmp_path: Path) -> JessSettings:
    return migrated_database.settings().model_copy(
        update={"data": DataSettings(root=data_folder(tmp_path / "dätä of"))}
    )


@pytest.fixture
async def desk(
    settings: JessSettings,
    database: Database,
    user_id: UUID,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[Desk]:
    root, work = settings.data.root, Work(database, user_id)
    assert root is not None
    async with (
        model_desk(database, user_id, tmp_path) as models,
        code_desk(settings, work, models.secrets, tmp_path, monkeypatch) as code,
        library_desk(code, root, monkeypatch) as library,
    ):
        models.outside.models = [listed(LARGE, "0.000004", "0.00002"), listed(SMALL, "0.000001", "0.000005")]
        async with work.transaction() as session:
            await read_prices(session, models.secrets)
        reached = settings.model_copy(update={"secrets": reach(models.secrets)})
        monkeypatch.setattr(agents, "get_settings", lambda: reached)
        monkeypatch.setattr("jess.commands.runs.questions.UNDO_FOR", timedelta(0))
        yield Desk(library, models, reached)


async def test_a_question_ends_the_run_and_each_answer_goes_on_from_there_with_nothing_done_twice(desk: Desk) -> None:
    ask = f"said.append(str(jess.ask_user(card={WHICH!r}).answer))\n"
    make = 'jess.items_create(title="{} " + (said[-1] if said else "none"), space_id=given.text)\n'
    body = f"{make.format('Paint')}{ask}{make.format('Sand')}{ask}{make.format('Varnish')}"
    await keep(desk.library, "asks", body, tools=["items_create", "ask_user"])
    async with desk.library.code.work.transaction() as session:
        home = str(await space(session, "Home"))
        grants = grants_for(RunKind.AGENT, "background")
        await queue_run(session, runs_script, NewRun(RunKind.AGENT, "background", grants=grants))
    desk.models.outside.answers = [
        calls("scripts_run", name="asks", given={"text": home}),
        calls("final_result", said="Done"),
    ]
    await desk.work()
    for option in ("fri", "thu"):
        assert await desk.library.rows("SELECT id FROM runs WHERE script = 'asks'") == []
        await desk.answer(option)
        await desk.work()
    items = await desk.library.rows("SELECT title FROM items ORDER BY id")
    assert [each["title"] for each in items] == ["Paint none", "Sand Friday", "Varnish Thursday"]
    # The script ended once, and the model was asked twice in all: to run it, then with what it gave
    (ended,) = await desk.library.rows("SELECT result FROM runs WHERE script = 'asks'")
    assert (ended["result"], desk.models.outside.answers) == ("deliver", [])
    assert "Friday" in unmarked_in(desk.models.outside.calls)


async def test_a_question_to_a_model_is_typed_paid_by_the_run_and_written_in_the_script(desk: Desk) -> None:
    body = """
from typing import Literal

class Sort(BaseModel):
    kind: Literal["invoice", "other"]
    amount: float | None = None

sort = jess.decide("Is this an invoice?", given.text, Sort)
said.append(f"{sort.kind} {sort.amount}")
try:
    jess.decide(f"Is {given.text} an invoice?", "", Sort)
except jess.RefusedError as error:
    said.append(error.code)
"""
    await keep(desk.library, "sorts", body)
    async with desk.library.code.run() as held:
        # One that doesn't hold is asked again, once
        desk.models.outside.answers = [
            calls("final_result", kind="a bill"),
            calls("final_result", kind="invoice", amount=12.5),
        ]
        ran = await desk.library.run(held, "sorts", text="Invoice 7: 12.50")
        assert answered(ran) == ["invoice 12.5", "question_not_written"]
        (row,) = await desk.library.rows("SELECT cost FROM runs WHERE id = :id", id=held.id)
        assert row["cost"] > 0


async def test_someone_elses_words_reach_that_model_marked_only(desk: Desk) -> None:
    source_id = await desk.library.code.source(b"Invoice 7\n", "seven.txt")
    body = f"""
class Is(BaseModel):
    invoice: bool

name = jess.call("read_source", {{"source_id": "{source_id}"}})["file"]["name"]
said.append(str(jess.decide("Is this an invoice?", name, Is).invoice))
"""
    await keep(desk.library, "sorts", body, tools=["read_source"])
    async with desk.library.code.run() as held:
        desk.models.outside.answers = [calls("final_result", invoice=True)]
        ran = await desk.library.run(held, "sorts")
    assert answered(ran) == ["True"]
    assert "Is this an invoice?" in unmarked_in(desk.models.outside.calls)
    assert "seven.txt" not in unmarked_in(desk.models.outside.calls)
