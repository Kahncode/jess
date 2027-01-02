"""
The tools of the servers you connected (tech §5.2), as a run gets them: beside Jess's own, and never registered.

A run gets those of its own space: a chat's or a task's is that of what it is about. One about nothing in particular has
them all. What they add to the prompt is limited: past it, `services_find` finds the others.
"""

import json
import re
from dataclasses import dataclass, field
from typing import Any, override
from uuid import UUID

from pydantic import BaseModel, Field, RootModel
from sqlalchemy import select
from sqlalchemy.exc import NoResultFound
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.mcp.acting import UseTool
from jess.commands.mcp.apis.asking import check_arguments
from jess.commands.mcp.client import ToolRefusedError
from jess.commands.mcp.searching import check_given
from jess.commands.mcp.using import ServiceAnswer, Usable, answer_of, read_whole, usable_tools
from jess.commands.refused import CommandError
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.on_the_web import OnTheWeb
from jess.commands.runs.one_service import ServiceSaid
from jess.commands.settings import WebSearch, read_settings
from jess.db.chat_models import ChatItem
from jess.db.item_models import Item
from jess.db.time_models import Routine, Run
from jess.outside.sources import Whose, declare
from jess.tools.effects import EffectResult, run_effect
from jess.tools.registry import (
    SERVICE_ACTIONS,
    SERVICE_COMMANDS,
    SERVICE_READS,
    SERVICE_SEARCH,
    Call,
    Result,
    Tool,
    tool,
)
from jess.web.addresses import addresses_in

# In characters: about 6,000 tokens for them all
MOST_OFFERED = 24_000
_FOUND_AT_ONCE = 8
_FIND = "services_find"
# Jess's own search, in whose place those you picked are offered
_SEARCH = "web_search"
# As a model's service takes a tool's name, with what tells it from another of the same words
_SERVICE, _TOOL, _ID = 20, 32, 8

declare(ServiceAnswer, Whose.ROW, "service")


class _Arguments(RootModel[dict[str, Any]]):
    """Whatever the server asked for: it checks them itself."""


@dataclass(frozen=True)
class ServiceTool(Tool):
    """One of a connected server, as you accepted it."""

    usable: Usable | None = None
    schema_of: dict[str, Any] = field(default_factory=dict)

    @override
    def schema(self) -> dict[str, Any]:
        return {"type": "object", **self.schema_of}

    def size(self) -> int:
        return len(self.name) + len(self.description) + len(json.dumps(self.schema_of))


async def service_tools(held: HeldRun) -> list[ServiceTool]:
    """All that the run may use, offered or not: nothing past its grants and its space."""
    if SERVICE_SEARCH in held.grants:
        return await _that_search(held)
    if not held.grants & {SERVICE_READS, SERVICE_ACTIONS}:
        return []
    async with held.record.transaction() as session:
        try:
            space_id = await space_of_run(session, held.id)
        except NoResultFound:
            return []  # its item was removed meanwhile: no space is known to be its own
        usable = await usable_tools(session, space_id=space_id)
    if held.service is not None:
        usable = [each for each in usable if each.server_id == held.service.server_id]
    return [_as_tool(each) for each in usable if (SERVICE_ACTIONS if each.pin.acts else SERVICE_READS) in held.grants]


async def _that_search(held: HeldRun) -> list[ServiceTool]:
    """Those you picked to search the web, whatever their space: only a researcher has them, and it knows no space."""
    async with held.record.transaction() as session:
        if (await read_settings(session)).web_search is not WebSearch.CONNECTION:
            return []
        usable = await usable_tools(session, searches=True)
    return [_as_tool(each) for each in usable if not each.pin.acts]


async def service_tool(held: HeldRun, name: str) -> ServiceTool | None:
    """As it is at the call: a tool withheld, turned off or gone since it was offered is none."""
    return next((each for each in await service_tools(held) if each.name == name), None)


async def with_services(held: HeldRun, own: list[Tool]) -> list[Tool]:
    """What the model is told of: Jess's own, those of the services within the limit, and those it found."""
    services, shown, left = await service_tools(held), [], MOST_OFFERED
    if held.web is not None and services:
        own = [each for each in own if each.name != _SEARCH]
    for each in services:
        if each.name in held.found or each.size() <= left:
            left -= 0 if each.name in held.found else each.size()
            shown.append(each)
    all_shown = len(shown) == len(services)
    return [each for each in own if each.name != _FIND or not all_shown] + shown


async def space_of_run(session: AsyncSession, run_id: UUID) -> UUID | None:
    """
    That of its task, else of what its chat was opened on, else of its routine. A sub-run's is that of its run.

    None: it is about nothing in particular. NoResultFound: the item it is about is gone.
    """
    run = await session.get_one(Run, run_id)
    if run.parent_run_id is not None:
        return await space_of_run(session, run.parent_run_id)
    if run.item_id is not None:
        return (await session.execute(select(Item.space_id).where(Item.id == run.item_id))).scalar_one()
    if (chat_id := run.chat_id or run.works_for_id) is not None:
        first = select(Item.space_id).join(ChatItem, ChatItem.item_id == Item.id).where(ChatItem.chat_id == chat_id)
        return (await session.execute(first.order_by(ChatItem.id).limit(1))).scalar_one_or_none()
    return (await session.execute(select(Routine.space_id).where(Routine.name == run.routine))).scalar_one_or_none()


def _as_tool(usable: Usable) -> ServiceTool:
    acts = usable.pin.acts
    asks = " It does something outside Jess: it asks the user first, unless they allowed it." if acts else ""
    return ServiceTool(
        name=_name(usable),
        description=f"{usable.pin.title}, in {usable.service}, a service the user connected.{asks}\n"
        f"{usable.pin.description}",
        arguments=_Arguments,
        function=_function(usable),
        given_to=frozenset(),
        commands=SERVICE_COMMANDS[SERVICE_ACTIONS if acts else SERVICE_READS],
        answers=EffectResult if acts else ServiceAnswer,
        usable=usable,
        schema_of=usable.pin.input,
    )


def _name(usable: Usable) -> str:
    return f"{_slug(usable.service, _SERVICE)}_{_slug(usable.name, _TOOL)}_{usable.tool_id.hex[-_ID:]}"


def _function(usable: Usable) -> Any:  # noqa: ANN401 - a tool's function
    async def use(call: Call, given: _Arguments) -> Result:
        required = usable.pin.input.get("required", [])
        if isinstance(required, list) and any(each not in given.root for each in required):
            raise ToolRefusedError
        check_arguments(usable.pin, given.root)
        if call.held.web is not None:
            return await _search(call, call.held.web, usable, given.root)
        if usable.pin.acts:
            return await run_effect(call, UseTool.of(usable, given.root))
        text, failed = await read_whole(call.held.record, call.held.client, usable, given.root)
        if call.held.service is not None and not failed:
            call.held.service.answers.append(ServiceSaid(_name(usable), usable.name, given.root, text))
        return Result(f"Read from {usable.service}", answer_of(usable, text, failed=failed))

    return use


async def _search(call: Call, web: OnTheWeb, usable: Usable, arguments: dict[str, Any]) -> Result:
    """For a researcher: what it answers gives the addresses it may open next, as any search's results do."""
    check_given(web, arguments)
    try:
        text, failed = await read_whole(call.held.record, call.held.client, usable, arguments)
    except CommandError:
        web.refused += 1
        raise
    answer = answer_of(usable, text, failed=failed)
    if failed:
        web.refused += 1
    else:
        web.searched += 1
        web.given |= addresses_in(answer.text)
    return Result(f"Searched with {usable.service}", answer)


def _slug(text: str, length: int) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:length] or "tool"


class FindServices(BaseModel):
    words: str = Field(min_length=1, max_length=200, description="What the tool should do, in a few words")


class FoundTool(BaseModel):
    name: str
    title: str
    service: str


class FoundTools(BaseModel):
    tools: list[FoundTool]


# As the user accepted them
declare(FoundTools, Whose.YOURS)
declare(FoundTool, Whose.YOURS)


@tool(
    _FIND,
    "Find a tool of the services the user connected, when none of those you have does what is needed. There are more"
    " than you are shown. Those it finds are yours to call from the next step on.",
    FindServices,
    answers=FoundTools,
)
async def find(call: Call, wanted: FindServices) -> Result:
    words = set(re.findall(r"\w+", wanted.words.lower()))

    def score(each: ServiceTool) -> int:
        return sum(word in f"{each.name} {each.description}".lower() for word in words)

    ranked = sorted(await service_tools(call.held), key=score, reverse=True)
    best = [each for each in ranked if score(each)][:_FOUND_AT_ONCE]
    call.held.found.update(each.name for each in best)
    tools = [
        FoundTool(name=each.name, title=each.usable.pin.title, service=each.usable.service)
        for each in best
        if each.usable
    ]
    return Result(f"Found {len(tools)} tools", FoundTools(tools=tools))
