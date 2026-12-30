"""What the tools of the servers you connected can do (tech §5.2), as the trust rules list it: one action for each tool."""

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.effects.actions import OwnAction
from jess.commands.effects.limits import Limit
from jess.db.mcp_models import McpServerRow, McpToolRow
from shared.mcp_contract import mcp_connection


async def servers_with_actions(session: AsyncSession) -> dict[str, tuple[str, dict[str, OwnAction]]]:
    """By connection: what you call the server, and what the tools you accepted do. Reads are none."""
    query = (
        select(McpServerRow, McpToolRow)
        .join(McpToolRow, McpToolRow.server_id == McpServerRow.id)
        .where(McpToolRow.acts.is_(True))
        .order_by(McpServerRow.id, McpToolRow.name)
    )
    found: dict[str, tuple[str, dict[str, OwnAction]]] = {}
    for server, tool in (await session.execute(query)).all():
        actions = found.setdefault(mcp_connection(server.id), (server.name, {}))[1]
        # Accepted, so there is one
        pin: dict[str, Any] = tool.pin or {}
        limit = Limit.DELETES if tool.deletes else Limit.NONE
        actions[tool.action] = OwnAction(does=does(pin["title"], server.name), limit=limit)
    return found


async def tool_action_of(session: AsyncSession, connection: str, action: str) -> OwnAction | None:
    """None: the tool is gone, or this is no tool's."""
    return (await servers_with_actions(session)).get(connection, ("", {}))[1].get(action)


def does(title: str, service: str) -> str:
    """After "Jess may": what one tool is, by the title its server gave it."""
    return f'use "{title}" in {service}'
