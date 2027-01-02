"""
What a local server asked for and wasn't let (tech §5.2): another site than those on its card is offered to you, once.

One of its card that it asked without its key can't be helped: the page of the connection says so.
"""

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.kinds import ApprovalKind, register_kind
from jess.commands.decisions.templates import ApprovePayload, Fact
from jess.commands.layer import Actor, Command, execute
from jess.commands.mcp.local.commands import AllowServerHost, NoteKeyMissed
from jess.commands.mcp.local.runs import HOSTS, SERVER
from jess.commands.mcp.views import ServerNotFoundError, read_package_row, read_server_row
from jess.commands.proposals.asking import propose
from jess.commands.secrets.reached import follow_reached
from jess.db.run_models import RunReached
from jess.db.time_models import Run
from shared.domains import is_public
from shared.mcp_contract import MOST_HOSTS


class ServerHostKind(ApprovalKind):
    name = "mcp.host"
    own_times = ("expires_at",)
    undated = "It doesn't reach it until you say yes, whenever that is"

    def describe(self, action: Command[Any]) -> ApprovePayload:
        return self.describe_for(action, None)

    def describe_for(self, action: Command[Any], about: dict[str, Any] | None) -> ApprovePayload:
        if not isinstance(action, AllowServerHost):
            msg = f"{self.name} approves a site a local server may reach"
            raise TypeError(msg)
        name = str((about or {}).get("name", "A connection"))
        facts = [
            Fact(label="Connection", value=name),
            Fact(label="Site", value=action.host),
            Fact(label="From now on", value="It can send there what I give it, and its keys"),
        ]
        return ApprovePayload(title=f"Let {name} reach this?", facts=facts, yes_label="Allow", no_label="Don't")


HOST = register_kind(ServerHostKind())


@follow_reached
async def follow(session: AsyncSession, recorded: set[UUID]) -> None:
    query = (
        select(Run.state, RunReached.host)
        .join(Run, Run.id == RunReached.run_id)
        .where(RunReached.id.in_(recorded), RunReached.result == "refused", Run.state[SERVER].as_string().is_not(None))
    )
    rows = (await session.execute(query)).all()
    refused = {(state[SERVER], host, host in state[HOSTS]) for state, host in rows if state is not None}
    for server_id, host, had in sorted(refused):
        await _refused(session, UUID(server_id), host, had=had)


async def _refused(session: AsyncSession, server_id: UUID, host: str, *, had: bool) -> None:
    """`had`: its run was started with this host. One that you allowed, or took away, since then says nothing."""
    try:
        row, server = await read_package_row(session, server_id), await read_server_row(session, server_id)
    except ServerNotFoundError:
        return  # removed meanwhile
    if had or host in row.hosts:
        if had and host in row.hosts and row.keys and not row.key_missed:
            await execute(session, NoteKeyMissed(server_id=server_id), actor=Actor.JESS)
    elif is_public(host) and len(row.hosts) < MOST_HOSTS:
        action = AllowServerHost(server_id=server_id, host=host)
        await propose(session, HOST, action, f"{server_id}:{action.host}", {"name": server.name})
