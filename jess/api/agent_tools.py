"""The tools of `/mcp` (tech §1.20): all that a key opens by MCP is in `TOOLS`, each with the right that opens it."""

import hashlib
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from jess.api import idempotency
from jess.api.agent_guard import idempotency_key
from jess.chat.agents import SaidToJess, answer_when_ready, read_answer, say
from jess.chat.sending import Words
from jess.commands.agent_keys import doing
from jess.commands.agent_keys.doing import WorkingOn
from jess.commands.agent_keys.items import NewThing, ThingChanges, ThingsWanted, find_things, read_thing
from jess.db.agent import Agent

Once = Annotated[
    str,
    Field(
        min_length=1,
        max_length=idempotency.MAX_KEY_LENGTH,
        description="A new random id for each change. To try the same change again, send the same one: it applies once",
    ),
]
ItemId = Annotated[UUID, Field(description="Its id, as find_tasks gives it")]


class _Of(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_id: ItemId


class _Add(NewThing):
    once: Once


class _Change(ThingChanges):
    item_id: ItemId
    once: Once


class _Talk(BaseModel):
    """A message to Jess, or the answer to one, asked for again."""

    model_config = ConfigDict(extra="forbid")
    text: Words | None = Field(default=None, description="What you ask or hand over, in plain words")
    chat_id: UUID | None = Field(default=None, description="A chat you started, to go on in it")
    once: Once | None = None
    message_id: UUID | None = Field(default=None, description="Alone: the message whose answer you want")

    @model_validator(mode="after")
    def _one(self) -> Self:
        says = self.text is not None and self.once is not None and self.message_id is None
        asks_again = self.message_id is not None and self.text is None and self.chat_id is None
        if not says and not asks_again:
            msg = "Give text and once, or message_id alone"
            raise ValueError(msg)
        return self


class _Finish(_Of):
    once: Once


class _Work(WorkingOn):
    item_id: ItemId
    once: Once
    stop: bool = Field(default=False, description="You no longer work on it")


# The turn a call opened, in its session, to start once it is committed
TURN = "jess.agents_turn"


@dataclass(frozen=True)
class AgentTool:
    name: str
    title: str
    description: str
    right: Literal["read", "add", "update", "talk"]
    takes: type[BaseModel]
    run: Callable[[AsyncSession, Agent, Any], Awaitable[BaseModel]]
    # Its work goes on once it is committed: what waits for it, from its answer
    later: Callable[[FastAPI, UUID, Agent, dict[str, Any]], Awaitable[BaseModel]] | None = None

    @property
    def writes(self) -> bool:
        return self.right != "read"

    def is_open_to(self, agent: Agent) -> bool:
        rights = {"read": agent.can_read, "add": agent.can_add, "update": agent.can_update} | {"talk": agent.can_talk}
        return rights[self.right]


async def _read(session: AsyncSession, agent: Agent, given: _Of) -> BaseModel:
    return await read_thing(session, agent, given.item_id)


async def _add(session: AsyncSession, agent: Agent, given: _Add) -> BaseModel:
    return await doing.add(session, agent, NewThing(**given.model_dump(exclude={"once"})))


async def _change(session: AsyncSession, agent: Agent, given: _Change) -> BaseModel:
    changes = ThingChanges(**given.model_dump(exclude={"once", "item_id"}, exclude_unset=True))
    return await doing.change(session, agent, given.item_id, changes)


async def _finish(session: AsyncSession, agent: Agent, given: _Finish) -> BaseModel:
    return await doing.finish(session, agent, given.item_id)


async def _work(session: AsyncSession, agent: Agent, given: _Work) -> BaseModel:
    if given.stop:
        return await doing.stop_work(session, agent, given.item_id)
    return await doing.work_on(session, agent, given.item_id, WorkingOn(link=given.link, minutes=given.minutes))


async def _talk(session: AsyncSession, agent: Agent, given: _Talk) -> BaseModel:
    if given.message_id is not None:
        return await read_answer(session, agent, given.message_id)
    found, run_id = await say(session, agent, SaidToJess(text=given.text or "", chat_id=given.chat_id))
    session.info[TURN] = run_id
    return found


async def _answered(app: FastAPI, user_id: UUID, agent: Agent, answer: dict[str, Any]) -> BaseModel:
    message_id, within = UUID(answer["message_id"]), app.state.settings.agents.answer_within_seconds
    return await answer_when_ready(app.state.database, app.state.turns, user_id, agent, message_id, within=within)


TOOLS = (
    AgentTool(
        "find_tasks",
        "Find tasks",
        "Find the user's tasks, projects and goals, by words in them or by what they are. Each comes with its id.",
        "read",
        ThingsWanted,
        find_things,
    ),
    AgentTool(
        "read_task",
        "Read a task",
        "Read a task, a project or a goal whole: its notes, what is under it, what must be done before it, and what"
        " waits for it.",
        "read",
        _Of,
        _read,
    ),
    AgentTool(
        "add_task",
        "Add a task",
        "Add a task, a project or a goal. Look for it first with find_tasks: it may be there already.",
        "add",
        _Add,
        _add,
    ),
    AgentTool(
        "update_task",
        "Update a task",
        "Change a task, a project or a goal: only what you give changes. To mark it done, use finish_task.",
        "update",
        _Change,
        _change,
    ),
    AgentTool(
        "finish_task",
        "Mark a task done",
        "Mark a task, a project or a goal done. Refused while something under it is still open.",
        "update",
        _Finish,
        _finish,
    ),
    AgentTool(
        "work_on_task",
        "Say what you work on",
        "Say that you are working on a task, before you start, so that nobody else takes it. It lapses by itself.",
        "update",
        _Work,
        _work,
    ),
    AgentTool(
        "talk_to_jess",
        "Talk to Jess",
        "Ask Jess, the user's assistant, what it knows in this key's spaces, or give it work to do. Give `text` and"
        " `once`, with `chat_id` to go on in a chat you started. While the answer's state is working or"
        " waiting_for_user, call this again with only its `message_id`. What would reach someone waits for the user's yes:"
        " `asked` says what waits, and what came of it when you ask again.",
        "talk",
        _Talk,
        _talk,
        _answered,
    ),
)


async def call(session: AsyncSession, agent: Agent, tool: AgentTool, given: BaseModel) -> dict[str, Any]:
    """The tool's answer, in the agent's transaction. A change sent again answers what it did the first time."""
    if not tool.writes or getattr(given, "message_id", None) is not None:
        return (await tool.run(session, agent, given)).model_dump(mode="json")
    asked = given.model_dump_json(exclude_unset=True, exclude={"once"})
    key = idempotency_key(agent, getattr(given, "once"))  # noqa: B009 - each tool that writes takes it
    hashed = hashlib.sha256(f"{tool.name}:{asked}".encode()).digest()
    if (stored := await idempotency.claim(session, key, hashed)) is not None:
        return json.loads(stored.body)
    answer = (await tool.run(session, agent, given)).model_dump(mode="json")
    response = idempotency.StoredResponse(200, "application/json", json.dumps(answer).encode())
    await idempotency.store(session, key, hashed, response)
    return answer
