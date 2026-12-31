"""A planning rule in your own words that broke (tech §3.6, D171): its plan waits, the rule is mended, and it is planned."""

from types import SimpleNamespace
from typing import Any
from uuid import UUID

import pytest

from jess.ai.failures import NoModelKeyError
from jess.chat.instead import goes_on_in
from jess.commands.decisions.answering import answer_card
from jess.commands.decisions.templates import ChooseAnswer
from jess.commands.planning import own_answers
from jess.commands.repairs import mending
from jess.commands.repairs.mending import Fix
from jess.commands.repairs.rules import mend_rule
from jess.db.decision_models import Decision
from jess.jobs.queue import DATABASE_CONTEXT_KEY, USER_ARGUMENT
from jess.sandbox.running import NoSandboxError
from tests.model_run_rows import MODEL_RUNS
from tests.rules_desk import SCRIPT, RulesDesk, its_tests
from tests.skill_desk import noted
from tests.test_own_rules import desk, settings

__all__ = ["desk", "settings"]
PATH = "library/scripts/bad_rule"
BREAKS, WORKS = "return [Answer()][len(given.task.title)]", "return Answer()"
OPEN_CARDS = "SELECT id FROM decisions WHERE kind = 'scripts.stuck' AND state = 'open'"
REPAIRS = "SELECT id FROM runs WHERE status = 'running' AND state->>'repair_id' <> ''"


def _fix(body: str) -> Fix:
    tests = its_tests("bad_rule") + "\n\ndef test_more() -> None:\n    assert run\n"
    code = SCRIPT.format(body=body, about="It doesn't answer")
    return Fix.model_validate(
        {"files": [{"path": f"{PATH}.py", "text": code}, {"path": f"{PATH}_test.py", "text": tests}]}
    )


async def _mend(desk: RulesDesk) -> None:
    """The one repair that is queued."""
    [row] = await desk.library.rows(REPAIRS)
    context: Any = SimpleNamespace(additional_context={DATABASE_CONTEXT_KEY: desk.plan.work.database})
    await mend_rule(context, run_id=str(row["id"]), **{USER_ARGUMENT: str(desk.plan.work.user_id)})


async def _answer_card(desk: RulesDesk, card: dict[str, Any], option: str) -> None:
    async with desk.plan.work.transaction() as session:
        row = await session.get_one(Decision, card["id"])
        await answer_card(session, desk.plan.client, row.id, row.version, ChooseAnswer(option=option))
        await goes_on_in(session, row)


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

    asked = noted(monkeypatch)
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
    assert await desk.library.rows(REPAIRS) == []

    # How many tries a repair takes was tested above
    monkeypatch.setattr(mending, "TRIES", 1)
    await _answer_card(desk, card, "try_again")
    await _mend(desk)
    assert len(told) == 4
    [card] = await desk.library.rows(OPEN_CARDS)
    await _answer_card(desk, card, "leave_out")
    assert (await desk.plan.replan()).refusal is None

    # Turned on again, it isn't given up on for good
    [rule] = await desk.rules()
    await desk.change(rule, is_on=True)
    assert (await desk.plan.replan()).refusal is not None
    await _mend(desk)
    assert len(told) == 5


@pytest.mark.parametrize("cut", ["no model", "no sandbox"])
async def test_a_repair_that_was_cut_short_is_taken_up_where_it_was(
    desk: RulesDesk, monkeypatch: pytest.MonkeyPatch, cut: str
) -> None:
    """The script is ahead of the rule by then, and no card asks."""
    await _broken(desk, monkeypatch, f"{BREAKS}  # Again")
    await desk.plan.replan()
    if cut == "no model":
        # You tried again after its card: how many tries it takes is not what is tested
        monkeypatch.setattr(mending, "TRIES", 1)
        await _mend(desk)
        [card] = await desk.library.rows(OPEN_CARDS)
        await _answer_card(desk, card, "try_again")
    monkeypatch.setattr(mending, "TRIES", 3)
    # A first fix is in use, then nothing more can be done
    fixes = [_fix(WORKS if cut == "no sandbox" else BREAKS)]
    asked: list[None] = []

    async def answers(*_: object) -> Fix:
        asked.append(None)
        if not fixes:
            raise NoModelKeyError
        return fixes.pop()

    async def away(*_: object, **__: object) -> None:
        why = "it is away"
        raise NoSandboxError(why)

    monkeypatch.setattr(mending, "_answer", answers)
    with monkeypatch.context() as patched:
        if cut == "no sandbox":
            patched.setattr(own_answers, "run_program", away)
        await _mend(desk)
    assert await desk.library.rows(OPEN_CARDS) == []

    assert (await desk.plan.replan()).refusal is not None
    if cut != "no sandbox":
        fixes.append(_fix(WORKS))
    before = len(asked)
    await _mend(desk)
    # A fix that does needs no other
    assert len(asked) - before == (cut != "no sandbox")
    [waiting] = await desk.library.rows("SELECT id FROM plan_runs WHERE status = 'running'")
    assert (await desk.plan.carry_out(UUID(str(waiting["id"])))).refusal is None
