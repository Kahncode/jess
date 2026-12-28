"""An MCP server as Settings shows it (features §18b): never a key or a token."""

from datetime import datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.views import Health
from jess.commands.decisions.views import database_now
from jess.commands.layer import NotFoundError
from jess.commands.mcp.pins import Difference, Pin, differences
from jess.commands.secrets.expiring import WARN_BEFORE
from jess.commands.secrets.inventory import SecretView, list_secrets
from jess.db.mcp_models import McpServerRow, McpToolRow, ServerProblem
from shared.mcp_contract import Way, mcp_connection
from shared.secrets_contract import Kind


class ToolState(StrEnum):
    ACCEPTED = "accepted"
    # The server describes it otherwise, or it is new: no run gets it until your yes
    CHANGED = "changed"
    NEW = "new"
    GONE = "gone"


class ToolView(BaseModel):
    id: UUID
    name: str
    # As you accepted it; as the server offers it, for a new one
    title: str
    description: str
    # The server says so: it reads only, or it does something, which asks first
    acts: bool
    deletes: bool
    # You let Jess use it
    on: bool
    state: ToolState
    # What to say yes to, once it changed or is new
    offered: str | None
    differences: list[Difference]


class ServerView(BaseModel):
    id: UUID
    space_id: UUID
    name: str
    address: str
    transport: Literal["http", "sse"] | None
    way: Way
    key_header: str
    key_prefix: str
    # Only you write in it: what it answers isn't someone else's words
    only_you_write: bool
    health: Health
    problem: ServerProblem | None
    broken_since: datetime | None
    # When the sign-in or the key ends by itself, if it does
    ends_at: datetime | None
    tools: list[ToolView]
    secrets: list[SecretView]


class ServerNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such connection")


class ToolNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such tool")


async def read_server_row(session: AsyncSession, server_id: UUID, *, lock: bool = False) -> McpServerRow:
    query = select(McpServerRow).where(McpServerRow.id == server_id).execution_options(populate_existing=True)
    row = (await session.execute(query.with_for_update() if lock else query)).scalar_one_or_none()
    if row is None:
        raise ServerNotFoundError
    return row


async def tool_rows(session: AsyncSession, server_id: UUID | None = None) -> list[McpToolRow]:
    """Of one server, or of all, by their names."""
    query = select(McpToolRow).order_by(McpToolRow.server_id, McpToolRow.name)
    if server_id is not None:
        query = query.where(McpToolRow.server_id == server_id)
    return list((await session.execute(query.execution_options(populate_existing=True))).scalars())


async def list_servers(session: AsyncSession) -> list[ServerView]:
    """Every server you connected, the oldest first."""
    query = select(McpServerRow).order_by(McpServerRow.created_at, McpServerRow.id)
    rows = (await session.execute(query.execution_options(populate_existing=True))).scalars().all()
    now, secrets, tools = await database_now(session), await list_secrets(session), await tool_rows(session)
    return [
        _view(
            row,
            [each for each in tools if each.server_id == row.id],
            [each for each in secrets if each.connection == mcp_connection(row.id)],
            now,
        )
        for row in rows
    ]


async def read_server(session: AsyncSession, server_id: UUID) -> ServerView:
    for view in await list_servers(session):
        if view.id == server_id:
            return view
    raise ServerNotFoundError


def is_usable(tool: McpToolRow) -> bool:
    """Whether a run may have it: on, there, and as you accepted it."""
    return tool.is_on and tool.pin is not None and tool.offered is None and not tool.gone


def _view(row: McpServerRow, tools: list[McpToolRow], secrets: list[SecretView], now: datetime) -> ServerView:
    ends_at = next((each.expires_at for each in secrets if each.kind is not Kind.OAUTH_CLIENT), None)
    health = Health.WORKING if row.problem is None else Health.BROKEN
    if health is Health.WORKING and ends_at is not None and ends_at - WARN_BEFORE <= now:
        health = Health.EXPIRING
    return ServerView.model_validate(
        {name: getattr(row, name) for name in _COPIED}
        | {"health": health, "ends_at": ends_at, "tools": [_tool(each) for each in tools], "secrets": secrets}
    )


_COPIED = (
    *("id", "space_id", "name", "address", "transport", "way", "key_header", "key_prefix"),
    *("only_you_write", "problem", "broken_since"),
)


def _tool(row: McpToolRow) -> ToolView:
    accepted = Pin.model_validate(row.pin) if row.pin else None
    offered = Pin.model_validate(row.offered) if row.offered else None
    shown = accepted or offered
    assert shown is not None  # noqa: S101 - the database holds one or the other
    state = ToolState.ACCEPTED if offered is None else ToolState.CHANGED if accepted else ToolState.NEW
    return ToolView(
        id=row.id,
        name=row.name,
        title=shown.title,
        description=shown.description,
        acts=shown.acts,
        deletes=shown.deletes,
        on=row.is_on,
        state=ToolState.GONE if row.gone else state,
        offered=offered.digest() if offered else None,
        differences=differences(accepted, offered) if offered else [],
    )
