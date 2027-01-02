"""The commands that write a server's tools (tech §5.2): what it lists, what you let Jess use, and your yes to a change."""

import uuid
from typing import Literal, Self
from uuid import UUID

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.views import database_now
from jess.commands.layer import Actor, Command, CommandError, Done, execute
from jess.commands.mcp.commands import change_row, example_server, forget_rules
from jess.commands.mcp.pins import ListedTool, Pin
from jess.commands.mcp.views import ToolNotFoundError, read_server_row, tool_rows
from jess.db.mcp_models import McpServerRow, McpToolRow
from jess.db.user import require_user
from shared.tool_use import tool_action


class ToolChangedAgainError(CommandError):
    code = "tool_changed"

    def __init__(self) -> None:
        super().__init__("The service changed this tool since you looked: look at it again")


class SaveTools(Command[int]):
    """
    The server answered with its tools. Its value: how many wait for your yes.

    The first list is what you connected: its reads are on, and its actions too, which ask each time. Later, one that is
    new or that changed is kept beside what you accepted, and no run gets it.
    """

    command = "mcp.save_tools"
    final = True
    server_id: UUID
    tools: tuple[ListedTool, ...]
    # None: it runs in the sandbox
    transport: Literal["http", "sse", "api"] | None

    async def apply(self, session: AsyncSession) -> Done[int]:
        row = await read_server_row(session, self.server_id, lock=True)
        first = row.listed_at is None
        known = {each.name: each for each in await tool_rows(session, row.id)}
        waiting = [
            each for each in self.tools if await save_tool(session, row.id, each, known.get(each.name), first=first)
        ]
        for gone in known.keys() - {each.name for each in self.tools}:
            await change_row(session, known[gone], gone=True)
        listed_at = row.listed_at or await database_now(session)
        await change_row(session, row, transport=self.transport, problem=None, broken_since=None, listed_at=listed_at)
        said = f"{row.name} works: {len(self.tools)} tools"
        if waiting:
            said += f". Changed or new, so I don't use them until you say yes: {len(waiting)}"
        return Done(said, len(waiting), space_id=row.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        pin = Pin(title="Add a note", description="Adds a note", input={"type": "object"}, acts=True, deletes=False)
        tools = (ListedTool(name="add_note", pin=pin),)
        return cls(server_id=await example_server(session), tools=tools, transport="http")


async def save_tool(
    session: AsyncSession, server_id: UUID, tool: ListedTool, row: McpToolRow | None, *, first: bool
) -> bool:
    """`first`: it is part of what you connect, so it is on. Whether it waits for a yes instead."""
    now = tool.pin.stored()
    if row is not None:
        same = row.pin == now
        await change_row(session, row, offered=None if same else now, gone=False)
        return not same
    accepted = {"pin": now, "acts": tool.pin.acts, "deletes": tool.pin.deletes} if first else {"offered": now}
    ids = {"id": uuid.uuid7(), "user_id": await require_user(session), "server_id": server_id}
    named = {"name": tool.name, "action": tool_action(tool.name), "is_on": first}
    await session.execute(insert(McpToolRow).values(**ids, **named, **accepted))
    return not first


class PickTool(Command[None]):
    """Let Jess use a tool, or not."""

    command = "mcp.pick_tool"
    final = True
    only_yours = True
    server_id: UUID
    tool_id: UUID
    on: bool

    async def apply(self, session: AsyncSession) -> Done[None]:
        tool, server = await _read_tool(session, self.server_id, self.tool_id)
        if self.on and tool.pin is None:
            raise ToolChangedAgainError  # a new one is accepted, as it is shown
        await change_row(session, tool, is_on=self.on)
        said = "Jess may use" if self.on else "Jess no longer uses"
        return Done(f"{said} {tool.name} of {server.name}", None, space_id=server.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        saved = await SaveTools.example(session)
        await execute(session, saved, actor=Actor.JESS)
        return cls(server_id=saved.server_id, tool_id=(await tool_rows(session, saved.server_id))[0].id, on=False)


class AcceptTool(Command[None]):
    """Your yes to a tool that is new or that changed, exactly as you saw it. What you allowed of it before asks again."""

    command = "mcp.accept_tool"
    final = True
    only_yours = True
    server_id: UUID
    tool_id: UUID
    # The digest of what you saw (`ToolView.offered`)
    offered: str

    async def apply(self, session: AsyncSession) -> Done[None]:
        tool, server = await _read_tool(session, self.server_id, self.tool_id)
        pin = Pin.model_validate(tool.offered) if tool.offered else None
        if pin is None or pin.digest() != self.offered:
            raise ToolChangedAgainError
        accepted = {"pin": tool.offered, "acts": pin.acts, "deletes": pin.deletes, "offered": None, "is_on": True}
        # One that acts now no longer searches
        stops = tool.searches and pin.acts
        await change_row(session, tool, **accepted, **({"searches": False} if stops else {}))
        if stops:
            from jess.commands.mcp.searching import search_by_itself_again  # noqa: PLC0415 - which uses this module

            await search_by_itself_again(session)
        await forget_rules(session, server.id, tool.action)
        return Done(f"Accepted {tool.name} of {server.name} as it is now", None, space_id=server.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        saved = await SaveTools.example(session)
        await execute(session, saved, actor=Actor.JESS)
        pin = saved.tools[0].pin.model_copy(update={"description": "Adds a note, and shares it"})
        changed = saved.model_copy(update={"tools": (ListedTool(name="add_note", pin=pin),)})
        await execute(session, changed, actor=Actor.JESS)
        [tool] = await tool_rows(session, saved.server_id)
        return cls(server_id=saved.server_id, tool_id=tool.id, offered=pin.digest())


async def _read_tool(session: AsyncSession, server_id: UUID, tool_id: UUID) -> tuple[McpToolRow, McpServerRow]:
    """ToolNotFoundError: also for a tool of another server."""
    query = select(McpToolRow).where(McpToolRow.id == tool_id, McpToolRow.server_id == server_id)
    query = query.with_for_update().execution_options(populate_existing=True)
    if (tool := (await session.execute(query)).scalar_one_or_none()) is None:
        raise ToolNotFoundError
    return tool, await read_server_row(session, tool.server_id)
