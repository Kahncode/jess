"""What a run's code may only ask: to reach a service (D167), and more disk than its files may take."""

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.kinds import ApprovalKind, register_kind
from jess.commands.decisions.templates import ApprovePayload, Fact
from jess.commands.decisions.views import DecisionView
from jess.commands.layer import Command
from jess.commands.proposals.asking import propose
from jess.commands.workspaces.hosts import AllowHost, not_allowed
from jess.commands.workspaces.room import MoreRoom, most_mb, room_mb


class CodeHostKind(ApprovalKind):
    name = "proposals.code_host"
    undated = "Code doesn't reach it until you say yes, whenever that is"

    def describe(self, action: Command[Any]) -> ApprovePayload:
        if not isinstance(action, AllowHost):
            msg = f"{self.name} approves a service code may reach"
            raise TypeError(msg)
        facts = [
            Fact(label="Service", value=action.host),
            Fact(label="From now on", value="Any code I run can send it what I know, and read what it answers"),
        ]
        return ApprovePayload(title="Let my code reach this?", facts=facts, yes_label="Allow", no_label="Don't")


class RoomKind(ApprovalKind):
    name = "proposals.workspace_room"
    undated = "The files stay as they are until you say yes, whenever that is"

    def describe(self, action: Command[Any]) -> ApprovePayload:
        if not isinstance(action, MoreRoom):
            msg = f"{self.name} approves more room for working files"
            raise TypeError(msg)
        whose = "All tasks together" if action.workspace_id is None else "One task"
        facts = [Fact(label="Whose files", value=whose), Fact(label="Up to", value=f"{action.mb} MB on the server")]
        return ApprovePayload(
            title="Give my working files more room?", facts=facts, yes_label="Allow", no_label="Keep the limit"
        )


CODE_HOST, ROOM = register_kind(CodeHostKind()), register_kind(RoomKind())


async def propose_host(session: AsyncSession, host: str) -> DecisionView | None:
    """None when there is nothing to ask: code may reach it already, or you said no."""
    action = AllowHost(host=host)
    return await propose(session, CODE_HOST, action, action.host) if await not_allowed(session, [action.host]) else None


async def propose_room(session: AsyncSession, workspace_id: UUID | None) -> DecisionView | None:
    """Twice what there is. None when that is the most, or you said no."""
    now = await room_mb(session, workspace_id)
    if workspace_id is not None and now >= most_mb():
        return None
    action = MoreRoom(workspace_id=workspace_id, mb=2 * now)
    return await propose(session, ROOM, action, f"{workspace_id or 'all'}:{action.mb}")
