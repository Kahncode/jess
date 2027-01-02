"""What a run's code may only ask: to reach a service (D167), and more disk than its files may take."""

from typing import Any, override
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.kinds import ApprovalKind, register_kind
from jess.commands.decisions.templates import ApprovePayload, Fact
from jess.commands.decisions.views import DecisionView
from jess.commands.layer import Command
from jess.commands.proposals.asking import propose
from jess.commands.workspaces.hosts import AllowHost, not_allowed
from jess.commands.workspaces.room import MoreRoom, most_mb, room_mb


class ScriptWants(BaseModel):
    """What the card says of the script that wants a service, worked out by code from what it declares."""

    script: str
    is_new: bool
    # "Your mail, your files"
    reads: str
    # The name of the saved key it uses there
    key: str | None


class CodeHostKind(ApprovalKind):
    name = "proposals.code_host"
    own_times = ("expires_at",)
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

    @override
    def describe_for(self, action: Command[Any], about: dict[str, Any] | None) -> ApprovePayload:
        """Asked for a script: which one, and what it can read."""
        if about is None or not isinstance(action, AllowHost):
            return self.describe(action)
        wants = ScriptWants.model_validate(about)
        name = wants.script.replace("_", " ").capitalize()
        facts = [
            Fact(label="Service", value=action.host),
            Fact(label="Wanted by", value=f"{name}, a new script" if wants.is_new else name),
            Fact(label="It reads", value=wants.reads),
            Fact(label="Key", value=wants.key or "None saved"),
            Fact(label="From then on", value="Any script of mine can send your data there, without asking"),
            Fact(label="Still asks", value="Emails, invitations and payments"),
        ]
        return ApprovePayload(
            title="Let my scripts send to this service", facts=facts, yes_label="Allow it", no_label="Don't allow it"
        )


class RoomKind(ApprovalKind):
    name = "proposals.workspace_room"
    own_times = ("expires_at",)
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


async def propose_host(session: AsyncSession, host: str, wants: ScriptWants | None = None) -> DecisionView | None:
    """
    None when there is nothing to ask: code may reach it already, or you said no. One card for a host, whoever asks.

    `wants`: the script that does.
    """
    action, why = AllowHost(host=host), None if wants is None else wants.model_dump(mode="json")
    if not await not_allowed(session, [action.host]):
        return None
    return await propose(session, CODE_HOST, action, action.host, why)


async def propose_room(session: AsyncSession, workspace_id: UUID | None) -> DecisionView | None:
    """Twice what there is. None when that is the most, or you said no."""
    now = await room_mb(session, workspace_id)
    if workspace_id is not None and now >= most_mb():
        return None
    action = MoreRoom(workspace_id=workspace_id, mb=2 * now)
    return await propose(session, ROOM, action, f"{workspace_id or 'all'}:{action.mb}")
