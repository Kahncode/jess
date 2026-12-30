"""
A tool of a connected service, called from a script (tech §4.6, §5.8): of an MCP server or of an API alike.

It is the run's own tool, as `jess.tools.services` gives it: of its space, as you accepted it, a read marked as someone
else's words, and an action through your trust rules. The script holds no key and reaches no host for it.
"""

from dataclasses import replace
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, StringConstraints

from jess.commands.effects.requesting import RequestEffect
from jess.commands.mcp.using import ServiceAnswer, ToolNotUsableError
from jess.tools.effects import EffectResult
from jess.tools.registry import Call, Result, tool
from jess.tools.services import service_tools


class ServiceUse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Of the tool, as you have it or as services_find gives it
    name: Annotated[str, StringConstraints(min_length=1, max_length=100)]
    # What it takes, as its schema says
    arguments: dict[str, Any] = {}


@tool(
    "services_use",
    "Use a tool of a service the user connected, by its name. One that reads answers with a ServiceAnswer. One that does"
    " something asks the user first, unless they allowed it, and answers with an EffectResult.",
    ServiceUse,
    answers=(ServiceAnswer, EffectResult),
    commands=(RequestEffect,),
    only_in_scripts=True,
)
async def use(call: Call, wanted: ServiceUse) -> Result:
    # By the id its name ends with, so that a script goes on once you call the service otherwise
    its = wanted.name.rpartition("_")[2]
    found = next((each for each in await service_tools(call.held) if each.name.rpartition("_")[2] == its), None)
    if found is None:
        raise ToolNotUsableError
    return await found.function(
        replace(call, commands=found.commands), found.arguments.model_validate(wanted.arguments)
    )
