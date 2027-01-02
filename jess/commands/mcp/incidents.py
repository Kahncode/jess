"""
The two cards about an MCP server (tech §5.2), one of each at most, however often it is met.

It ended: until you sign in again, and only for one that worked. It changed its tools: until you said yes, or turned
them off. Neither asks for an answer: the app opens the connection.
"""

import hashlib
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.incidents import CloseConnectionCards
from jess.commands.decisions.beside import Beside, ServerBeside
from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChoosePayload, Option, Template
from jess.commands.decisions.views import DecisionView, database_now
from jess.commands.layer import Actor, Command, execute
from jess.commands.mcp.finding.rows import matter_of_server
from jess.commands.mcp.pins import Pin
from jess.commands.mcp.views import ServerNotFoundError, read_server_row, tool_rows
from jess.commands.runs.cards import when
from jess.db.mcp_models import McpServerRow, McpToolRow, ServerProblem
from jess.db.notification_models import NotificationKind


class _AboutServer(DecisionKind):
    template = Template.CHOOSE
    standing = True
    by_time = True

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:  # noqa: ARG002
        return None

    def depends_on(self, matter_key: str) -> str | None:
        return f"connection:{matter_key.rpartition(':')[2]}"

    async def beside(self, session: AsyncSession, card: DecisionView) -> Beside | None:
        try:
            row = await read_server_row(session, UUID(card.matter_key.rpartition(":")[2]))
        except ServerNotFoundError:
            return None
        waiting = [each.name for each in await tool_rows(session, row.id) if _waits(each)]
        return ServerBeside(
            server_id=row.id,
            name=row.name,
            problem=ServerProblem(row.problem) if row.problem else None,
            since=row.broken_since,
            waiting=waiting,
        )


class ServerEnded(_AboutServer):
    name = "mcp.ended"
    notifies = NotificationKind.FAILURE


class ServerChanged(_AboutServer):
    name = "mcp.changed"


register_kind(ServerEnded())
register_kind(ServerChanged())


async def follow_server(session: AsyncSession, server_id: UUID) -> None:
    """Raise its cards, or close them, as it is now."""
    row = await read_server_row(session, server_id)
    if row.problem is None:
        await _close(session, f"{ServerEnded.name}:{row.id}", f"{row.name} works again")
    elif row.broken_since is not None:
        await _raise_ended(session, row)
    waiting = [each for each in await tool_rows(session, row.id) if _waits(each)]
    if not waiting:
        await _close(session, f"{ServerChanged.name}:{row.id}", f"Nothing of {row.name} waits for a yes any more")
        return
    offered = sorted(f"{each.id} {Pin.model_validate(each.offered).digest()}" for each in waiting)
    many = "1 tool" if len(waiting) == 1 else f"{len(waiting)} tools"
    payload = ChoosePayload(
        title=f"{row.name} changed or added {many}",
        line="I don't use them until you say yes to what they are now. The others go on.",
        options=[Option(key="open", label="See what changed"), Option(key="later", label="Not now")],
    )
    card = RaiseDecision(
        kind=ServerChanged.name,
        matter_key=f"{ServerChanged.name}:{row.id}",
        material=hashlib.sha256("\n".join(offered).encode()).hexdigest(),
        payload=payload,
        decide_by=await database_now(session),
    )
    await execute(session, card, actor=Actor.JESS)


async def close_server_cards(session: AsyncSession, server_id: UUID, name: str) -> None:
    """It was removed: those above, and the one that waited for your yes to it."""
    about = [f"{kind.name}:{server_id}" for kind in (ServerEnded, ServerChanged)]
    for matter in (*about, matter_of_server(server_id)):
        await _close(session, matter, f"{name} was removed")


async def _raise_ended(session: AsyncSession, row: McpServerRow) -> None:
    assert row.broken_since is not None  # noqa: S101 - its caller saw it
    payload = ChoosePayload(
        title=f"I can't use {row.name} any more"[:120],
        line=f"Since {await when(session, row.broken_since)}. I go on without its tools until you sign in again.",
        options=[Option(key="reconnect", label="Reconnect"), Option(key="open", label="Open Connections")],
    )
    card = RaiseDecision(
        kind=ServerEnded.name,
        matter_key=f"{ServerEnded.name}:{row.id}",
        material=row.broken_since.isoformat(),
        payload=payload,
        decide_by=row.broken_since,
    )
    await execute(session, card, actor=Actor.JESS)


async def _close(session: AsyncSession, matter: str, why: str) -> None:
    await execute(session, CloseConnectionCards(matters=(matter,), why=why), actor=Actor.JESS)


def _waits(tool: McpToolRow) -> bool:
    """A new one, or one you use that changed. One you turned off asks nothing."""
    return tool.offered is not None and not tool.gone and (tool.is_on or tool.pin is None)
