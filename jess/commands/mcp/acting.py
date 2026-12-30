"""
A tool of a connected server that does something, as an effect (tech §1.5, §5.2): your trust rules decide.

Code can't tell whom it reaches, so it reaches someone, can't be undone, and a run that read outside words always asks.
Its card shows every argument: the short ones as facts, the long ones quoted whole.
"""

import json
from typing import Any, ClassVar, override
from uuid import UUID

from pydantic import Field

from jess.commands.decisions.templates import Fact
from jess.commands.effects.actions import (
    Declared,
    Doing,
    Effect,
    EffectFailedError,
    TargetState,
    register_effect,
)
from jess.commands.effects.limits import Limit
from jess.commands.effects.tool_actions import does
from jess.commands.mcp.client import ToolRefusedError
from jess.commands.mcp.using import Usable, opened, read_usable
from shared.mcp_contract import mcp_connection
from shared.sign_in_contract import Provider
from shared.tool_use import ToolUse, tool_action

_LONGEST_FACT, _MOST_FACTS, _TITLE, _TARGET = 160, 9, 200, 1024


class UseTool(Effect):
    """One that says it only adds."""

    action = "mcp.call"
    provider: ClassVar[Provider | None] = None
    listed = False
    does = "use a connected service"
    happened = "It did it"
    did_not = "It didn't"
    yes_label = "Do it"
    no_label = "Don't"
    server_id: UUID
    space_id: UUID
    tool_id: UUID
    # As you accepted them
    service: str
    tool: str
    tool_title: str
    pin: str
    arguments: dict[str, Any] = Field(default_factory=dict)

    @classmethod
    def of(cls, tool: Usable, arguments: dict[str, Any]) -> UseTool:
        kind = UseToolThatDeletes if tool.pin.deletes else UseTool
        return kind(
            server_id=tool.server_id,
            space_id=tool.space_id,
            tool_id=tool.tool_id,
            service=tool.service,
            tool=tool.name,
            tool_title=tool.pin.title,
            pin=tool.pin.digest(),
            arguments=arguments,
        )

    @override
    async def read_target(self, doing: Doing) -> TargetState:
        await self._usable(doing)
        return TargetState(version=self.pin)

    async def _usable(self, doing: Doing) -> Usable:
        """The tool as it is now, which must be what this was made for."""
        async with doing.work.transaction() as session:
            tool = await read_usable(session, self.tool_id)
        if tool.pin.digest() != self.pin or tool.space_id != self.space_id:
            msg = f"{tool.service} changed since I asked"
            raise EffectFailedError(msg)
        return tool

    @override
    def declare(self, target: TargetState | None) -> Declared:
        texts = [each for _, each in self._written() if each]
        return Declared(
            connection=mcp_connection(self.server_id),
            space_id=self.space_id,
            target=self._target(),
            text="\n\n".join(texts) or None,
            reaches_others=True,
            undoable=False,
            tool=ToolUse.of(self.tool, self.arguments),
        )

    def _target(self) -> str:
        """By the short values, as a name or an id: a long text worded again is still the same thing."""
        short = {name: value for name, value in self.arguments.items() if len(_shown(value)) <= _LONGEST_FACT}
        whole = f"{self.tool} {json.dumps(short, sort_keys=True, ensure_ascii=False)}"
        return whole if len(whole) <= _TARGET else f"{self.tool} {ToolUse.of(self.tool, short).arguments}"

    @override
    def rule_action(self) -> str:
        return tool_action(self.tool)

    @override
    def allows(self) -> str:
        return does(self.tool_title, self.service)

    @override
    def title(self) -> str:
        return f"{self.tool_title} in {self.service}"[:_TITLE]

    @override
    def facts(self, target: TargetState | None) -> list[Fact]:
        shown = [Fact(label=name, value=value) for name, value in self._written() if _fits(name, value)]
        return [Fact(label="Service", value=self.service), Fact(label="Tool", value=self.tool), *shown[:_MOST_FACTS]]

    @override
    def quoted(self, target: TargetState | None) -> str | None:
        """Every argument no fact shows."""
        shown = {each.label for each in self.facts(target)[2:]}
        rest = [(name, value) for name, value in self._written() if name not in shown]
        return "\n\n".join(f"{name}:\n{value}" for name, value in rest) or None

    @override
    def for_checker(self, target: TargetState | None) -> list[Fact]:
        facts = [Fact(label="Service", value=self.service), Fact(label="Tool", value=self.tool)]
        for name, value in list(self.arguments.items())[:_MOST_FACTS]:
            exact = isinstance(value, bool | int | float)
            said = _shown(value) if exact else f"{len(_shown(value))} characters, shown to the user"
            facts.append(Fact(label=name if _fits(name, said) else "Argument", value=said))
        return facts

    def _written(self) -> list[tuple[str, str]]:
        return [(name, _shown(value)) for name, value in self.arguments.items()]

    @override
    async def perform(self, doing: Doing) -> None:
        tool = await self._usable(doing)
        try:
            async with opened(doing.work, doing.client, tool) as server:
                answer = await server.use(self.tool, self.arguments)
        except ToolRefusedError as error:
            # It was sent, and the server says it did nothing
            raise EffectFailedError(str(error)) from None
        if answer.is_error:
            msg = f"{self.service} said that it couldn't do it"
            raise EffectFailedError(msg)


class UseToolThatDeletes(UseTool):
    """One that may change or delete what is there: you are told at least."""

    action = "mcp.call_deletes"
    limit = Limit.DELETES


register_effect(UseTool)
register_effect(UseToolThatDeletes)


def _shown(value: object) -> str:
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)


def _fits(name: str, value: str) -> bool:
    """On one line of a card, as it is: nothing trimmed, nothing hidden."""
    plain = value.isprintable() and value == value.strip() and name.isprintable() and name == name.strip()
    return plain and 0 < len(value) <= _LONGEST_FACT and 0 < len(name) <= _LONGEST_FACT
