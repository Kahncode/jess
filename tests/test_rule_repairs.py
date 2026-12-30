"""A planning rule in your own words that broke (tech §3.6, D171): its plan waits, the rule is mended, and it is planned."""

from types import SimpleNamespace
from typing import Any
from uuid import UUID

import pytest

from jess.chat.instead import try_again_in
from jess.commands.decisions.answering import answer_card
from jess.commands.decisions.templates import ChooseAnswer
from jess.commands.repairs import mending
from jess.commands.repairs.mending import Fix
from jess.commands.repairs.rules import mend_rule
from jess.commands.runs.leases import HeldRun
from jess.db.decision_models import Decision
from jess.jobs import Work
from jess.jobs.queue import DATABASE_CONTEXT_KEY, USER_ARGUMENT
from tests.rules_desk import SCRIPT, RulesDesk, its_tests
from tests.run_rows import MODEL_RUNS
from tests.test_own_rules import desk, settings

__all__ = ["desk", "settings"]
PATH = "library/scripts/bad_rule"


def _fix(body: str) -> Fix:
    tests = its_tests("bad_rule") + "\n\ndef test_more() -> None:\n    assert run\n"
    code = SCRIPT.format(body=body, about="It doesn't answer")
    return Fix.model_validate(
        {"files": [{"path": f"{PATH}.py", "text": code}, {"path": f"{PATH}_test.py", "text": tests}]}
    )


async def _mend(desk: RulesDesk) -> None:
    """The one repair that is queued."""
    [row] = await desk.library.rows("SELECT id FROM runs WHERE status = 'running' AND state->>'repair_id' <> ''")
    context: Any = SimpleNamespace(additional_context={DATABASE_CONTEXT_KEY: desk.plan.work.database})
    await mend_rule(context, run_id=str(row["id"]), **{USER_ARGUMENT: str(desk.plan.work.user_id)})


async def _broken(desk: RulesDesk, monkeypatch: pytest.MonkeyPatch, becomes: str) -> list[str]:
    """Planned, then the rule breaks. What each try was told."""
    told: list[str] = []

    async def answers(_: object, __: object, ___: object, asked: str) -> Fix:
        told.append(asked)
        return _fix(becomes)

    async def nothing(*_: object) -> None:
        return None

    monkeypatch.setattr(mending, "_answer", answers)
    monkeypatch.setattr(mending, "_shows_nothing", nothing)
    monkeypatch.setattr(mending, "_look", nothing)
    await desk.plan.task("Call Marta", 60, mode="call")
    await desk.propose()
    await desk.say_yes()
    await desk.plan.replan()
    await desk.swap("return [Answer()][len(given.task.title)]")
    await desk.plan.task("Call Bruno", 60, mode="call")
    return told


async def test_the_replan_waits_and_is_made_once_the_rule_is_mended(
    desk: RulesDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    told = await _broken(desk, monkeypatch, "return Answer()")
    before = await desk.plan.blocks()
    [was] = await desk.rules()
    assert (await desk.plan.replan()).refusal is not None
    assert await desk.plan.blocks() == before
    # A second refusal starts no second repair
    await desk.plan.replan()

    asked: list[frozenset[str]] = []
    work = HeldRun.work

    def noted(held: HeldRun, commands: frozenset[str] = frozenset()) -> Work:
        asked.append(commands)
        return work(held, commands)

    monkeypatch.setattr(HeldRun, "work", noted)
    await _mend(desk)
    assert frozenset().union(*asked) == MODEL_RUNS["scripts.mend_rule", "yours"].commands

    [rule] = await desk.rules()
    assert rule["parameters"]["version"] != was["parameters"]["version"]
    assert len(told) == 1
    assert "IndexError" in told[0]
    assert "Bruno" not in told[0]
    [waiting] = await desk.library.rows("SELECT id FROM plan_runs WHERE status = 'running'")
    assert (await desk.plan.carry_out(UUID(str(waiting["id"])))).refusal is None
    assert "Call Bruno" in await desk.plan.blocks()
    assert await desk.library.rows("SELECT id FROM decisions WHERE kind = 'scripts.stuck'") == []


async def test_a_rule_that_cannot_be_mended_is_one_card_and_goes_when_you_plan_without_it(
    desk: RulesDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    told = await _broken(desk, monkeypatch, "return [Answer()][len(given.task.title)]")
    await desk.plan.replan()
    await _mend(desk)
    await desk.plan.replan()
    assert len(told) == 3
    [card] = await desk.library.rows("SELECT id FROM decisions WHERE kind = 'scripts.stuck'")
    assert await desk.library.rows("SELECT id FROM runs WHERE status = 'running' AND state->>'repair_id' <> ''") == []

    async with desk.plan.work.transaction() as session:
        row = await session.get_one(Decision, card["id"])
        await answer_card(session, desk.plan.client, row.id, row.version, ChooseAnswer(option="try_again"))
        await try_again_in(session, row)
    await _mend(desk)
    assert len(told) == 6
    cards = await desk.library.rows("SELECT id FROM decisions WHERE kind = 'scripts.stuck' AND state = 'open'")
    async with desk.plan.work.transaction() as session:
        row = await session.get_one(Decision, cards[0]["id"])
        await answer_card(session, desk.plan.client, row.id, row.version, ChooseAnswer(option="leave_out"))
    assert (await desk.plan.replan()).refusal is None
