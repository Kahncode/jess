"""
What another agent of yours asks for in its chat (tech §1.20): the tasks it adds or updates, as its key would by itself.

Each runs as the agent, in its key's own rights and spaces, so asking Jess gives a key nothing that it hasn't: what an
untrusted one adds waits for your yes, and Activity says that the agent did it.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.agent_keys import doing
from jess.commands.agent_keys.changing import AddForAgent, UpdateForAgent
from jess.commands.agent_keys.items import NewThing, ThingChanges
from jess.commands.agent_keys.letting_in import agent_with
from jess.commands.agent_keys.views import get_key
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.items.lifecycle import Complete
from jess.commands.refused import NotForAgentsError
from jess.db.agent import Agent, enter_as_agent
from jess.outside.sources import Whose, declare
from jess.tools.registry import FOR_AGENTS, Call, Result, tool

declare(doing.Did, Whose.ITEM)


class ChangedThing(ThingChanges):
    item_id: UUID


class FinishedThing(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_id: UUID


@asynccontextmanager
async def _as_agent(call: Call) -> AsyncIterator[tuple[AsyncSession, Agent]]:
    of = call.held.of_agent
    if of is None or not of.asks:
        raise NotForAgentsError(None)
    async with call.transaction() as session:
        agent = agent_with(await get_key(session, of.key_id))
        await enter_as_agent(session, agent)
        yield session, agent


@tool(
    "agent_add_task",
    "Add a task, a project or a goal that the agent asks for. Look for it first: it may be there already.",
    NewThing,
    answers=doing.Did,
    given_to=FOR_AGENTS,
    commands=(AddForAgent, RaiseDecision),
)
async def add(call: Call, new: NewThing) -> Result:
    async with _as_agent(call) as (session, agent):
        did = await doing.add(session, agent, new)
    return Result(did.summary or "", did)


@tool(
    "agent_update_task",
    "Change a task, a project or a goal as the agent asks: only what you give changes.",
    ChangedThing,
    answers=doing.Did,
    given_to=FOR_AGENTS,
    commands=(UpdateForAgent, RaiseDecision),
)
async def update(call: Call, wanted: ChangedThing) -> Result:
    changes = ThingChanges(**wanted.model_dump(exclude={"item_id"}, exclude_unset=True))
    async with _as_agent(call) as (session, agent):
        did = await doing.change(session, agent, wanted.item_id, changes)
    return Result(did.summary or "Nothing to change", did)


@tool(
    "agent_finish_task",
    "Mark a task, a project or a goal done, as the agent asks. Refused while something under it is still open.",
    FinishedThing,
    answers=doing.Did,
    given_to=FOR_AGENTS,
    commands=(Complete,),
)
async def finish(call: Call, wanted: FinishedThing) -> Result:
    async with _as_agent(call) as (session, agent):
        did = await doing.finish(session, agent, wanted.item_id)
    return Result(did.summary or "Nothing to change", did)
