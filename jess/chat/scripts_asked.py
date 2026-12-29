"""
A script that asked you something in a turn that was cut with its process (tech §4.6).

Where it was stays with that turn's run. The chat's next turn, which your answer starts, goes on from there, once: what
the script had done isn't done again.
"""

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select, update

from jess.agents.loop import SCRIPTS_RUN, Waiting, script_goes_on
from jess.commands.decisions.views import DecisionState, get_decision
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.questions import Asked, answered, use_answer
from jess.db.fencing import check_fence
from jess.db.plain import plain
from jess.db.time_models import Run
from jess.outside.gate import Gate

NO_ANSWER = {"answer": None, "detail": "They closed the question, or wrote something else instead"}
# Of a run's `state`, beside its history
_WAITING = "waiting"


class _Kept(BaseModel):
    call_id: str
    decision_id: UUID
    title: str
    script: dict[str, Any]


@dataclass(frozen=True)
class _Closed:
    """Its card is: you answered it, or something else took its place."""

    waiting: Waiting
    answer: dict[str, Any]


def kept(waiting: Waiting) -> dict[str, Any]:
    """What the run's state holds while it waits: nothing, for a question of the model's own."""
    if waiting.script is None:
        return {}
    said = _Kept(call_id=waiting.call_id, decision_id=waiting.decision_id, title=waiting.title, script=waiting.script)
    return {_WAITING: plain(said.model_dump(mode="json"))}


def still_kept(state: dict[str, Any]) -> dict[str, Any] | None:
    """What stays of a cut turn's state once its reply has the rest."""
    return {_WAITING: state[_WAITING]} if _WAITING in state else None


async def go_on_with_scripts(
    held: HeldRun, clock: Callable[[], datetime], gate: Gate, wait: Callable[[Waiting], Awaitable[dict[str, Any]]]
) -> list[str]:
    """
    Run each script of the chat's cut turns whose question is closed to its end, and give what the model reads of it.

    `wait`: for what it asks next.
    """
    said = []
    for closed in await _take(held):
        ended = await script_goes_on(held, closed.waiting, closed.answer, clock, gate)
        while isinstance(ended, Waiting):
            ended = await script_goes_on(held, ended, await wait(ended), clock, gate)
        assert closed.waiting.script is not None  # noqa: S101 - only a script's is kept
        name = closed.waiting.script["arguments"].get("name")
        content = json.dumps(ended, ensure_ascii=False)
        said.append(f"[{SCRIPTS_RUN} went on after the answer, from where it had asked: {name}]\n{content}")
    return said


async def _take(held: HeldRun) -> list[_Closed]:
    """Once: from here on, no other turn finds them."""
    async with held.work().transaction() as session:
        await check_fence(session, hold=True)
    taken = []
    async with held.record.transaction() as session:
        query = select(Run.id, Run.state).where(Run.chat_id == held.chat_id, Run.status == "interrupted")
        for run_id, state in (await session.execute(query.where(Run.state.is_not(None)).order_by(Run.id))).all():
            if state is None or _WAITING not in state:
                continue
            waiting = _Kept.model_validate(state[_WAITING])
            card = await get_decision(session, waiting.decision_id)
            if card.state == DecisionState.OPEN:
                continue
            await session.execute(update(Run).where(Run.id == run_id).values(state=None))
            answer = answered(card)
            if answer is not None and Asked.model_validate(card.about).used_by == run_id:
                # The turn that asked had gone on with it, and was cut after
                continue
            if answer is not None and not answer.used:
                await use_answer(session, card.id, held.id)
            asked = Waiting(waiting.call_id, waiting.decision_id, waiting.title, {}, waiting.script)
            taken.append(_Closed(asked, NO_ANSWER if answer is None else answer.content))
    return taken
