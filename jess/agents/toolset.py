"""A run's tools as Pydantic AI sees them. Each call goes through Jess's own executor, which checks it again."""

from collections.abc import Callable
from datetime import datetime
from typing import Any, override

from pydantic_ai import CallDeferred, RunContext
from pydantic_ai.tools import ToolDefinition
from pydantic_ai.toolsets import AbstractToolset
from pydantic_ai.toolsets.abstract import ToolsetTool
from pydantic_core import SchemaValidator, core_schema

from jess.commands.runs.leases import HeldRun
from jess.outside.gate import Gate
from jess.tools.executor import call_tool
from jess.tools.grants import offered
from jess.tools.registry import Stopped, Tool
from jess.tools.services import with_services

# Any object: the executor validates it, so that a wrong one is recorded, and answered with what is wrong
_ARGUMENTS = SchemaValidator(core_schema.dict_schema(core_schema.str_schema()))


class RunTools(AbstractToolset[None]):
    def __init__(self, held: HeldRun, clock: Callable[[], datetime], gate: Gate | None = None) -> None:
        self._held, self._clock, self._gate = held, clock, gate
        # The scripts that asked you something, by the ids of the calls that ran them
        self.stopped: dict[str, Stopped] = {}

    @property
    @override
    def id(self) -> str:
        return "jess"

    @override
    async def get_tools(self, ctx: RunContext[None]) -> dict[str, ToolsetTool[None]]:
        return {each.name: self._tool(each) for each in await with_services(self._held, offered(self._held))}

    def _tool(self, tool: Tool) -> ToolsetTool[None]:
        definition = ToolDefinition(
            name=tool.name,
            description=tool.description,
            parameters_json_schema=tool.schema(),
            # One that waits for you ends the loop, which goes on with your answer
            kind="external" if tool.waits else "function",
        )
        return ToolsetTool(toolset=self, tool_def=definition, max_retries=1, args_validator=_ARGUMENTS)

    @override
    async def call_tool(
        self, name: str, tool_args: dict[str, Any], ctx: RunContext[None], tool: ToolsetTool[None]
    ) -> dict[str, Any]:
        answered = await call_tool(self._held, name, tool_args, self._clock, self._gate)
        if answered.stopped is not None:
            # Its script asked you something: the loop ends, as for a tool that waits
            assert ctx.tool_call_id is not None  # noqa: S101 - a call has one
            self.stopped[ctx.tool_call_id] = answered.stopped
            raise CallDeferred
        return answered.content
