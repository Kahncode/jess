"""The tools of `/mcp` (tech §1.20): all that a key opens by MCP is in `TOOLS`, each with the right that opens it."""

import hashlib
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from jess.api import idempotency
from jess.api.agent_guard import idempotency_key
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


class _Finish(_Of):
    once: Once


class _Work(WorkingOn):
    item_id: ItemId
    once: Once
    stop: bool = Field(default=False, description="You no longer work on it")


@dataclass(frozen=True)
class AgentTool:
    name: str
    title: str
    description: str
    right: Literal["read", "add", "update"]
    takes: type[BaseModel]
    run: Callable[[AsyncSession, Agent, Any], Awaitable[BaseModel]]

    @property
    def writes(self) -> bool:
        return self.right != "read"

    def is_open_to(self, agent: Agent) -> bool:
        return {"read": agent.can_read, "add": agent.can_add, "update": agent.can_update}[self.right]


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
)


async def call(session: AsyncSession, agent: Agent, tool: AgentTool, given: BaseModel) -> dict[str, Any]:
    """The tool's answer, in the agent's transaction. A change sent again answers what it did the first time."""
    if not tool.writes:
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
