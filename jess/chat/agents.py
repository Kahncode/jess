"""
What another agent of yours says to Jess, with its key, and the answer it gets (tech §1.20).

It writes in chats of its own, which you read and may write in. A message is never yours: nothing in it counts as asked
for by you (`jess.commands.effects.deciding`). Each is answered once, by one turn, and its answer can be asked for as
often as needed, by the message's id.
"""

import asyncio
import re
from collections.abc import Sequence
from typing import Literal
from uuid import UUID, uuid7

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.ai.failures import OverLimitError
from jess.chat.sending import MessageNotFoundError, Words
from jess.chat.store import ChatNotFoundError, add_agents_message, close_lost, lock_chat, open_turn, touch, turn_at_work
from jess.chat.turns import Turns
from jess.commands.agent_keys.views import AgentKeyNotFoundError, get_key
from jess.commands.costs.ledger import Purpose, limit_reached
from jess.commands.decisions.templates import ApproveAnswer, Template
from jess.commands.decisions.views import DecisionState, DecisionView, read_decision
from jess.commands.mcp.finding.pasted import take_configurations
from jess.commands.models.roles import Role
from jess.commands.runs.questions import open_question_of
from jess.db.agent import Agent, may_talk
from jess.db.chat_models import Chat, Message
from jess.db.database import Database
from jess.db.effect_models import EffectRow
from jess.db.models import Decision
from jess.db.run_models import ToolCall
from jess.db.user import require_user
from jess.outside.markers import unmarked
from jess.parsing.keys import find_keys, without_keys

_MARKER = re.compile(r"\{\{\s*(?:date|time|amount)\s*:\s*(.*?)\s*\}\}")
_NOT_DONE = "I was stopped before I finished. Write again to have it done"


class SaidToJess(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Words = Field(description="What you ask Jess, or the work you give it, in plain words")
    chat_id: UUID | None = Field(default=None, description="To go on in a chat you started; none starts a new one")


class AskedForYes(BaseModel):
    """Something the user is asked before Jess does it."""

    what: str
    # `yes`: they agreed, and it is under way. `no` is final: don't ask for it again
    state: Literal["waiting", "yes", "done", "no", "failed", "uncertain"]


class AnswerToAgent(BaseModel):
    chat_id: UUID
    # Ask again with it
    message_id: UUID
    # `waiting_for_user`: Jess asked them something first, and goes on once they answered
    state: Literal["working", "waiting_for_user", "answered", "failed"]
    answer: str | None = None
    # When it failed: `over_limit`, or another code, and the words of it
    error: str | None = None
    why: str | None = None
    # What waits for the user's yes, and what came of it since
    asked: list[AskedForYes] = []


async def say(session: AsyncSession, agent: Agent, said: SaidToJess) -> tuple[AnswerToAgent, UUID | None]:
    """In the agent's transaction. With the turn to start; None: the one at work, or the next, reads it."""
    if (reached := await limit_reached(session, Purpose(Role.CHAT, agent_key_id=agent.key_id))) is not None:
        raise OverLimitError(reached[0])
    if said.chat_id is None:
        chat = Chat(id=uuid7(), user_id=await require_user(session), title=agent.name, agent_key_id=agent.key_id)
        session.add(chat)
        await session.flush()
    else:
        chat = await lock_chat(session, said.chat_id)
        if chat.agent_key_id != agent.key_id:
            raise ChatNotFoundError
        await close_lost(session, chat.id)
    message_id = await add_agents_message(session, chat, _without_secrets(said.text))
    run_id = None if await turn_at_work(session, chat.id) else await open_turn(session, chat)
    await touch(session, chat.id)
    return AnswerToAgent(chat_id=chat.id, message_id=message_id, state="working"), run_id


async def read_answer(session: AsyncSession, agent: Agent, message_id: UUID) -> AnswerToAgent:
    """How a message of its own stands."""
    query = select(Message).join(Chat, Chat.id == Message.chat_id)
    query = query.where(Message.id == message_id, Message.author == "agent", Chat.agent_key_id == agent.key_id)
    if (message := (await session.execute(query)).scalar_one_or_none()) is None:
        raise MessageNotFoundError
    found = AnswerToAgent(chat_id=message.chat_id, message_id=message_id, state="working")
    if message.run_id is None:
        return found
    found.asked = await _asked(session, message.run_id)
    replied = select(Message).where(Message.run_id == message.run_id, Message.author == "jess")
    if (reply := (await session.execute(replied)).scalar_one_or_none()) is None:
        if await open_question_of(session, message.run_id) is not None:
            found.state = "waiting_for_user"
        return found
    found.answer = _MARKER.sub(r"\1", unmarked(reply.text)) or None
    if reply.ended == "answer":
        found.state = "answered"
        return found
    reason = reply.reason or {"code": reply.ended, "words": _NOT_DONE}
    found.state, found.error, found.why = "failed", reason["code"], reason["words"]
    return found


async def _asked(session: AsyncSession, run_id: UUID) -> list[AskedForYes]:
    """The approvals its turn raised, each with what came of it. One asked again since stands for the one before it."""
    raised = select(ToolCall.decision_id).where(ToolCall.run_id == run_id, ToolCall.decision_id.is_not(None))
    approve = Decision.payload["template"].astext == Template.APPROVE.value
    # The job that asks again keeps the matter, and the run that asked first
    before, asker = aliased(Decision), ("arguments", "run_id")
    again = select(before.id).where(before.id.in_(raised), before.id < Decision.id)
    again = again.where(before.matter_key == Decision.matter_key)
    again = again.where(before.action[asker].astext == Decision.action[asker].astext).exists()
    ids: Sequence[UUID] = (
        (
            await session.execute(
                select(Decision.id).where(or_(Decision.id.in_(raised), again), approve).order_by(Decision.id)
            )
        )
        .scalars()
        .all()
    )
    cards = [await read_decision(session, each) for each in ids]
    made = select(EffectRow.decision_id, EffectRow.state).where(EffectRow.decision_id.in_(ids)).order_by(EffectRow.id)
    states = {row.decision_id: row.state for row in (await session.execute(made)).all()}
    return [
        AskedForYes(what=unmarked(each.payload.title), state=_came_of(each, states.get(each.id)))
        for each in cards
        if states.get(each.id) != "asked_again"
    ]


def _came_of(card: DecisionView, effect: str | None) -> Literal["waiting", "yes", "done", "no", "failed", "uncertain"]:
    if card.state is DecisionState.OPEN:
        return "waiting"
    if not (isinstance(card.answer, ApproveAnswer) and card.answer.approved):
        # One left unanswered is a no too
        return "no"
    match effect:
        case "done" | "failed" | "uncertain":
            return effect
        case _:
            return "yes"


async def answer_when_ready(  # noqa: PLR0913 - who asks, for what, and how long
    database: Database, turns: Turns, user_id: UUID, agent: Agent, message_id: UUID, *, within: float
) -> AnswerToAgent:
    """Its answer once there is one, or that Jess is still working when that takes longer than `within` seconds."""
    until = asyncio.get_running_loop().time() + within
    while True:
        # Before it looks, so that nothing that happens meanwhile is missed
        news = turns.news()
        async with database.transaction(user_id=user_id) as session:
            if not may_talk(await get_key(session, agent.key_id)):
                raise AgentKeyNotFoundError
            found = await read_answer(session, agent, message_id)
        left = until - asyncio.get_running_loop().time()
        if found.state != "working" or left <= 0:
            return found
        try:
            await asyncio.wait_for(news.wait(), left)
        except TimeoutError:
            return found


def _without_secrets(text: str) -> str:
    """An agent connects nothing: a configuration it pastes goes whole, with what it holds."""
    text = take_configurations(text).text
    return without_keys(text, find_keys(text))
