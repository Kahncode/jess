"""
When Jess's work needs a permission in Drive that the account doesn't give (features §15): one card, which says which.

It closes by itself once the sign-in gives it. Answered, it comes back the next day that work needs it.
"""

from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.incidents import CloseConnectionCards
from jess.commands.decisions.kinds import AnyAnswer, CardWords, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChoosePayload, Option, Template
from jess.commands.decisions.views import DecisionView, database_now
from jess.commands.layer import Actor, Command, execute
from shared.sign_in_contract import Permission

_NEEDS = {
    Permission.DRIVE_FILES: ("keep files of my own in your Drive", "Files I make"),
    Permission.DRIVE_READ: ("see the folders you pick in your Drive", "Let me see what you pick"),
    Permission.DRIVE_WRITE: ("write in the folders you pick in your Drive", "Let me write there"),
}


class DrivePermissionNeeded(DecisionKind):
    """Nothing to run: you allow it in Settings, then at Google."""

    name = "connections.drive_permission"
    template = Template.CHOOSE
    words = CardWords.OURS
    undated = "What needs it says so each time, and the rest of the work goes on"

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:  # noqa: ARG002
        return None


register_kind(DrivePermissionNeeded())


def needs(permission: Permission) -> str:
    """Whatever it is for, in words: "I need your permission to …"."""
    return _NEEDS.get(permission, _NEEDS[Permission.DRIVE_READ])[0]


async def ask_for_permission(session: AsyncSession, connection_id: UUID, account: str, permission: Permission) -> None:
    what = needs(permission)
    where = f"/settings/connections?open={connection_id}"
    payload = ChoosePayload(
        title=f"I need your permission to {what}",
        line=f"The files of a project are there. Allow it for {account} in [Settings, Connections]({where}): under"
        " Drive, choose what I see, then sign in to Google again and tick it there.",
        options=[Option(key="done", label="I allowed it"), Option(key="leave", label="Leave it")],
    )
    today = (await database_now(session)).date().isoformat()
    card = RaiseDecision(
        kind=DrivePermissionNeeded.name, matter_key=_matter(connection_id, permission), material=today, payload=payload
    )
    await execute(session, card, actor=Actor.JESS)


async def close_allowed(session: AsyncSession, connection_id: UUID, granted: tuple[Permission, ...]) -> None:
    """The sign-in gives these now."""
    matters = tuple(_matter(connection_id, each) for each in granted if each in _NEEDS)
    await execute(session, CloseConnectionCards(matters=matters, why="Drive is allowed now"), actor=Actor.JESS)


def _matter(connection_id: UUID, permission: Permission) -> str:
    return f"{DrivePermissionNeeded.name}:{connection_id}:{permission.value}"
