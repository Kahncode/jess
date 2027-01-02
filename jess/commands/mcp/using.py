"""
One use of a tool of a connected server (tech §5.2), in a run: a read's answer, and what an action needs too.

Before each, the server lists its tools again: one that isn't as you accepted it isn't used, and waits for your yes.
"""

from collections.abc import AsyncIterator
from contextlib import AbstractAsyncContextManager, asynccontextmanager, nullcontext
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from mcp_types import CallToolResult, ContentBlock, EmbeddedResource, TextContent
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import CommandError
from jess.commands.mcp.apis.asking import ApiSession
from jess.commands.mcp.client import Listing, Server, Session, Transport, session
from jess.commands.mcp.local.kept import local_session
from jess.commands.mcp.managing import ToolWithheldError, noting, server_of
from jess.commands.mcp.pins import ListedTool, Pin
from jess.commands.mcp.views import is_usable
from jess.commands.secrets.client import SecretsClient
from jess.db.mcp_models import McpServerRow, McpToolRow
from jess.db.plain import plain
from jess.db.user import require_user
from jess.jobs import Work
from shared.mcp_contract import McpUse

# What a run reads of one answer, in characters
LONGEST_ANSWER = 20_000


class ServiceAnswer(BaseModel):
    """
    What a tool of a connected service answered, `text` in its own words. `failed`: it couldn't, and `text` may say why.

    `cut`: it was longer than you can read at once, so ask for less.
    """

    server_id: UUID
    service: str
    text: str
    failed: bool = False
    cut: bool = False
    # Someone else may have written in it: always, unless the user said that only they do
    untrusted: bool


class ToolNotUsableError(CommandError):
    code = "tool_not_usable"

    def __init__(self) -> None:
        super().__init__("This tool can't be used now: the user sees why in Settings, Connections")


@dataclass(frozen=True)
class Usable:
    """A tool a run may have, as you accepted it."""

    tool_id: UUID
    server_id: UUID
    space_id: UUID
    service: str
    only_you_write: bool
    name: str
    pin: Pin
    server: Server


async def usable_tools(
    session: AsyncSession, *, space_id: UUID | None = None, tool_id: UUID | None = None, searches: bool = False
) -> list[Usable]:
    """Of the servers that work, in one order: those of the space, that one, or those that search, when it is given."""
    tools = select(McpServerRow, McpToolRow).join(McpToolRow, McpToolRow.server_id == McpServerRow.id)
    tools = tools.where(McpServerRow.problem.is_(None)).order_by(McpServerRow.id, McpToolRow.name)
    if space_id is not None:
        tools = tools.where(McpServerRow.space_id == space_id)
    if tool_id is not None:
        tools = tools.where(McpToolRow.id == tool_id)
    if searches:
        tools = tools.where(McpToolRow.searches)
    user_id = await require_user(session)
    rows = (await session.execute(tools.execution_options(populate_existing=True))).all()
    return [
        Usable(
            tool_id=tool.id,
            server_id=row.id,
            space_id=row.space_id,
            service=row.name,
            only_you_write=row.only_you_write,
            name=tool.name,
            pin=Pin.model_validate(tool.pin),
            server=server_of(row, user_id),
        )
        for row, tool in rows
        if is_usable(tool)
    ]


async def read_usable(session: AsyncSession, tool_id: UUID) -> Usable:
    for found in await usable_tools(session, tool_id=tool_id):
        return found
    raise ToolNotUsableError


@asynccontextmanager
async def opened(work: Work, client: SecretsClient, tool: Usable) -> AsyncIterator[Session | ApiSession]:
    """The server, once it said that the tool is still what you accepted. What is wrong with it is kept."""
    transport = tool.server.transport if tool.server.address is None else tool.server.transport or "http"
    async with noting(work, client, tool.server_id), _road(work, client, tool, transport) as server:
        tools = await server.tools()
        if next((each.pin for each in tools if each.name == tool.name), None) != tool.pin:
            raise ToolWithheldError(Listing(tools, transport))
        yield server


def _road(
    work: Work, client: SecretsClient, tool: Usable, transport: Transport | None
) -> AbstractAsyncContextManager[Session | ApiSession]:
    if transport is None:
        return local_session(work, client, tool.server)
    if transport == "api":
        use = McpUse(user=tool.server.user, connection=tool.server.connection, name=tool.name, arguments={})
        return nullcontext(ApiSession(client, use, ListedTool(name=tool.name, pin=tool.pin)))
    return session(client, tool.server, transport)


async def read_whole(work: Work, client: SecretsClient, tool: Usable, arguments: dict[str, Any]) -> tuple[str, bool]:
    """Use a tool that only reads: all it says, and whether it failed."""
    if tool.pin.acts:
        raise ToolNotUsableError
    async with opened(work, client, tool) as server:
        answer = await server.use(tool.name, arguments)
    return _said(answer), answer.is_error is True


def answer_of(tool: Usable, text: str, *, failed: bool) -> ServiceAnswer:
    """As a run reads it. It is someone else's words, unless you said only you write there."""
    return ServiceAnswer(
        server_id=tool.server_id,
        service=tool.service,
        text=text[:LONGEST_ANSWER],
        failed=failed,
        cut=len(text) > LONGEST_ANSWER,
        untrusted=not tool.only_you_write,
    )


def _said(answer: CallToolResult) -> str:
    parts = [each.text if isinstance(each, TextContent) else f"({_kind(each)}, not shown)" for each in answer.content]
    if not parts and answer.structured_content is not None:
        parts = [str(answer.structured_content)]
    return plain("\n\n".join(parts))


def _kind(part: ContentBlock) -> str:
    resource = part.resource if isinstance(part, EmbeddedResource) else None
    return resource.mime_type if resource is not None and resource.mime_type else part.type
