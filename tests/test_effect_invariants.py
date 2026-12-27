"""What no run may do about effects, whatever a tool's code tries (tech §1.17): act once stopped, or answer for you."""

from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands import Actor, execute
from jess.commands.decisions.answering import AnswerDecision
from jess.commands.decisions.raising import GuardedKindError, approval
from jess.commands.decisions.templates import ApproveAnswer
from jess.commands.decisions.views import database_now
from jess.commands.effects.actions import TargetState
from jess.commands.effects.approving import ApproveEffect, DeclineEffect, asked_of
from jess.commands.effects.cards import KIND
from jess.commands.effects.checker import Opinion
from jess.commands.effects.checking import Answers
from jess.commands.effects.journal import StartEffect
from jess.commands.effects.requesting import RequestEffect
from jess.commands.effects.trust import SetTrustRule
from jess.commands.layer import Command, NotForRunsError
from jess.db.database import Database
from jess.db.fencing import RunStoppedError
from jess.jobs import Work
from jess.tools.registry import RUN_COMMANDS
from shared.effect_contract import Level, TrustRules
from tests.agent_run import expire
from tests.effect_desk import COMMAND, DeleteThing, EffectDesk, effect_desk

MARTA, ANNA = "marta@example.com", "anna@example.com"


@pytest.fixture
async def desk(database: Database, user_id: UUID, tmp_path: Path) -> EffectDesk:
    return await effect_desk(Work(database, user_id), tmp_path)


async def test_nothing_is_done_once_the_token_is_void(desk: EffectDesk) -> None:
    async with desk.run("chat") as held:
        await expire(held)
        with pytest.raises(RunStoppedError):
            await desk.want(held, desk.move())

    assert (await desk.effects(), desk.things.moves) == ([], [])


async def test_no_run_answers_for_you(desk: EffectDesk) -> None:
    """Whatever a tool's code tries: a grant made or used, a rule, the tick, an answer, or a card past the decision."""
    card = await desk.asked(desk.move(guests=(MARTA,)))
    done = await desk.answer(await desk.asked(desk.move(DeleteThing)))
    async with desk.work.transaction() as session:
        asked: ApproveEffect = await asked_of(session, card.id)
        now = await database_now(session)
    yes = asked.model_copy(update={"decision_id": card.id, "dont_ask_again": True})
    rule = SetTrustRule(connection="jess", action="tests.move", space_id=desk.space_id, level=Level.SILENT)
    tick = ApproveAnswer(approved=True, dont_ask_again=True)
    commands: list[Command[Any]] = [
        yes,
        AnswerDecision(decision_id=card.id, version=card.version, answer=tick),
        StartEffect(effect_id=(await desk.effects())[-1].id),
        rule,
        DeclineEffect(decision_id=card.id),
    ]
    assert done.change_set_id is not None

    async with desk.run("chat") as held:
        for command in commands:
            with pytest.raises(NotForRunsError):
                async with held.work(RUN_COMMANDS).transaction() as session:
                    await execute(session, command, actor=Actor.JESS)
        past = approval(KIND, asked, matter_key="another", expires_at=now)
        async with held.work(RUN_COMMANDS).transaction() as session:
            with pytest.raises(GuardedKindError):
                await execute(session, past, actor=Actor.JESS)
        with pytest.raises(NotForRunsError):
            await held.client.keep_rules(TrustRules(user=held.id, rules=[]))


@pytest.mark.parametrize(("allowed", "tainted"), [(None, False), (Level.ASK, False), (Level.TELL, True)])
async def test_no_answer_of_the_safety_checker_turns_a_card_into_an_act(
    desk: EffectDesk,
    allowed: Level | None,
    tainted: bool,  # noqa: FBT001
) -> None:
    """Even one that says yes to the very question, given without being asked."""
    effect = desk.move(guests=(MARTA,))
    target = TargetState(version="1", facts={"When": "Monday"})
    async with desk.run("chat", tainted=tainted) as held:
        # Allowed by name, it would be asked of the checker: this is its question
        await desk.allow(MARTA)
        async with held.work(COMMAND).transaction() as session:
            would = (await execute(session, RequestEffect.of(effect, target, None, Answers()), actor=Actor.JESS)).value
        assert would.question is not None
        assert (would.effect_id, would.card) == (None, None)
        await desk.write("DELETE FROM trust_rules")
        if allowed is not None:
            await desk.allow(level=allowed)
        yes = Opinion(about=would.question.digest, doubt=None)
        async with held.work(COMMAND).transaction() as session:
            asked = (await execute(session, RequestEffect.of(effect, target, yes, Answers()), actor=Actor.JESS)).value

    assert asked.card is not None
    assert (asked.effect_id, await desk.effects(), desk.things.moves) == (None, [], [])


async def test_a_yes_to_another_question_is_a_doubt(desk: EffectDesk) -> None:
    await desk.allow(MARTA)
    yes = Opinion(about="0" * 64, doubt=None)
    async with desk.run("chat") as held, held.work(COMMAND).transaction() as session:
        target = TargetState(version="1", facts={"When": "Monday"})
        request = RequestEffect.of(desk.move(guests=(MARTA,)), target, yes, Answers())
        asked = (await execute(session, request, actor=Actor.JESS)).value

    assert asked.card is not None
    assert await desk.effects() == []
