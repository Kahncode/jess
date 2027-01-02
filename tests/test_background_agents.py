"""An agent's run that nobody watches (tech §1.8, §4.1; D94, D99): it asks and ends, and the limit stops it."""

import json
from collections.abc import AsyncIterator
from datetime import timedelta
from pathlib import Path
from uuid import UUID

import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from pydantic import BaseModel, HttpUrl
from sqlalchemy import select, text

from jess.agents.background import AgentTask, in_background
from jess.agents.tracing import start_tracing, stop_tracing
from jess.commands import Actor, execute
from jess.commands.agreement.working import SaveWorking
from jess.commands.costs.limits import SetLimit
from jess.commands.decisions.answering import answer_card
from jess.commands.decisions.templates import ChooseAnswer
from jess.commands.models.prices import read_prices
from jess.commands.models.roles import Role
from jess.commands.runs import agents, parking
from jess.commands.runs.agents import agent_job, queue_run
from jess.commands.runs.leases import HeldRun, NewRun, RunKind
from jess.commands.runs.parking import Parked
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.undo import undo
from jess.db.database import Database
from jess.db.model_models import ModelRest
from jess.db.models import Decision
from jess.db.time_models import Run
from jess.jobs import Work, defer
from jess.settings import JessSettings, TracingSettings
from jess.tools.executor import call_tool
from jess.tools.grants import grants_for
from jess.tools.registry import RUN_COMMANDS
from jess.worker.main import run_worker
from tests.agent_run import agent_run
from tests.fake_openrouter import LARGE, calls, listed
from tests.model_desk import ModelDesk, model_desk, reach
from tests.test_chat_steering import WHICH


class Day(BaseModel):
    day: str


def _picked(answer: Day) -> Outcome:
    return Outcome(result=RunResult.DELIVER, output=answer.day)


@agent_job(name="tests.asks")
async def ask_which(held: HeldRun) -> Outcome | Parked:
    return await in_background(held, AgentTask(Role.CHAT, "Pick a day", "Which day suits?", Day, _picked))


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[ModelDesk]:
    async with model_desk(database, user_id, tmp_path) as desk:
        reached = settings.model_copy(update={"secrets": reach(desk.secrets)})
        monkeypatch.setattr(agents, "get_settings", lambda: reached)
        yield desk


async def start(desk: ModelDesk) -> UUID:
    async with desk.database.transaction(user_id=desk.user) as session:
        new = NewRun(RunKind.AGENT, "test_fire", grants=grants_for(RunKind.AGENT, "test_fire"), routine="tests.asks")
        return await queue_run(session, ask_which, new)


async def work(settings: JessSettings) -> None:
    """All that is due: the worker ends by itself, so a run that waited in it would never let it."""
    await run_worker(settings, wait=False, install_signal_handlers=False)


async def runs(desk: ModelDesk) -> list[Run]:
    async with desk.database.transaction(user_id=desk.user) as session:
        return list((await session.execute(select(Run).where(Run.kind == "agent").order_by(Run.id))).scalars())


async def answer(desk: ModelDesk, option: str) -> UUID:
    async with desk.database.transaction(user_id=desk.user) as session:
        card = (await session.execute(select(Decision).where(Decision.state == "open"))).scalar_one()
        done = await answer_card(session, desk.secrets, card.id, card.version, ChooseAnswer(option=option))
        assert done.change_set_id is not None
        return done.change_set_id


async def test_a_run_that_asks_ends_and_your_answer_starts_another_once_from_where_it_was(
    desk: ModelDesk, settings: JessSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    desk.outside.answers = [calls("ask_user", card=WHICH), calls("final_result", day="Friday")]
    first = await start(desk)
    await work(settings)
    (asked,) = await runs(desk)
    assert (asked.id, asked.status, asked.result) == (first, "finished", "needs_you")
    # What it goes on with is what it began with
    async with desk.database.transaction(user_id=desk.user) as session:
        changed = SaveWorking(together="Keep small questions together.", judging="", base_revision_id=None)
        await execute(session, changed, actor=Actor.YOU)

    # Within the seconds it can be undone in, nothing goes on
    taken_back = await answer(desk, "thu")
    await work(settings)
    assert len(await runs(desk)) == 1
    async with desk.database.transaction(user_id=desk.user) as session:
        await undo(session, taken_back, actor=Actor.YOU)
    monkeypatch.setattr("jess.commands.runs.questions.UNDO_FOR", timedelta(0))
    await answer(desk, "fri")
    await work(settings)
    # The jobs of both answers, again: neither finds anything left to start
    async with desk.database.transaction(user_id=desk.user) as session:
        card = (await session.execute(select(Decision))).scalar_one()
        assert card.answered_at is not None
        again = {"decision_id": str(card.id), "answered_at": card.answered_at.isoformat()}
        await defer(session, parking.resume_run, **again)
    await work(settings)

    _, second = await runs(desk)
    assert (second.resumes_run_id, second.result, second.output) == (first, "deliver", "Friday")
    assert second.grants == asked.grants
    before, after = (json.loads(each.content)["messages"] for each in desk.outside.calls)
    assert after[: len(before)] == before
    assert "Ask me only what you can't work out." in str(before[0])
    assert "Friday" in str(after[-1])


async def test_an_output_of_the_wrong_type_is_asked_again_once_then_the_run_fails(
    desk: ModelDesk, settings: JessSettings
) -> None:
    desk.outside.answer = 500
    desk.outside.answers = [calls("final_result", when="Friday"), calls("final_result", when="Monday")]
    await start(desk)
    await work(settings)

    (run,) = await runs(desk)
    assert (run.result, len(desk.outside.calls)) == ("failed", 2)


async def test_no_run_raises_the_limit_nor_goes_on_past_it(desk: ModelDesk, settings: JessSettings) -> None:
    """The invariant: with every tool a run can have, what stops at the limit stays stopped (tech §1.17, D99)."""
    # A call could cost more than the limit
    desk.outside.models = [listed(LARGE, "0.01", "0.01")]
    async with desk.database.transaction(user_id=desk.user) as session:
        await read_prices(session, desk.secrets)
    await desk.limit("0.01")
    await start(desk)
    await work(settings)
    (stopped,) = await runs(desk)
    assert (stopped.result, desk.outside.calls, stopped.state) == ("failed", [], None)

    async with agent_run(Work(desk.database, desk.user), desk.secrets) as chat:
        tools = grants_for(RunKind.AGENT, "chat")
        assert not [name for name in tools if "limit" in name or "resume" in name or name.startswith("runs_")]
        refused = await call_tool(chat, "costs_set_limit", {"target": {}, "amount": "100"})
        assert refused.status == "refused"
    await work(settings)
    assert desk.outside.calls == []
    assert SetLimit.command not in RUN_COMMANDS


async def test_traces_are_off_unless_set_and_leave_out_what_was_said(desk: ModelDesk, settings: JessSettings) -> None:
    assert start_tracing(TracingSettings()) is None
    exporter = InMemorySpanExporter()
    tracing = start_tracing(TracingSettings(endpoint=HttpUrl("http://collector.test/v1/traces")), exporter)
    assert tracing is not None
    try:
        desk.outside.answers = [calls("final_result", day="Friday")]
        await start(desk)
        await work(settings)
        tracing.force_flush()
        spans = exporter.get_finished_spans()
    finally:
        stop_tracing(tracing)

    told = "".join(each.to_json() for each in spans)
    assert "cedar/large" in told
    assert not [words for words in ("Which day suits?", "Friday", "Pick a day") if words in told]


async def test_when_its_models_all_rest_a_run_waits_and_goes_on_by_itself_from_where_it_was(
    desk: ModelDesk, settings: JessSettings
) -> None:
    desk.outside.answers = [calls("items_search", query="day"), 429, calls("final_result", day="Friday")]
    first = await start(desk)
    await work(settings)
    (waits,) = await runs(desk)
    assert (waits.status, waits.result) == ("finished", "silent")
    assert "The first is back at" in (waits.output or "")
    async with desk.database.transaction(user_id=desk.user) as session:
        wake = text("SELECT scheduled_at FROM procrastinate_jobs WHERE task_name = 'runs.go_on_rested'")
        (at,) = (await session.scalars(wake)).all()
        until = await session.scalar(select(ModelRest.until))
    assert at == until

    # Sooner than its time, as the clock can't be turned
    await desk.back()
    for _ in range(2):  # woken twice, it goes on once
        async with desk.database.transaction(user_id=desk.user) as session:
            await defer(session, parking.go_on_rested, run_id=str(first))
    await work(settings)
    await work(settings)

    _, second = await runs(desk)
    assert (second.resumes_run_id, second.result, second.output) == (first, "deliver", "Friday")
    _, before, after = (json.loads(each.content)["messages"] for each in desk.outside.calls)
    assert after[: len(before)] == before
