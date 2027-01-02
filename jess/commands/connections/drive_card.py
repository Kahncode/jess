"""
When work needs a permission in Drive that the account doesn't give (features §15): one card, which says which.

It closes by itself once a sign-in gives it. Answered, it comes back another day that work needs it.
"""

from collections.abc import Collection
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.connections.incidents import CloseConnectionCards
from jess.commands.decisions.kinds import AnyAnswer, CardWords, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChoosePayload, Option, Template
from jess.commands.decisions.views import DecisionView, database_now
from jess.commands.layer import Actor, Command, execute
from shared.sign_in_contract import Permission, lacking

_IN_DRIVE = (Permission.DRIVE_FILES, Permission.DRIVE_READ, Permission.DRIVE_WRITE)


class DrivePermissionNeeded(DecisionKind):
    """Nothing to run: you allow it in Settings, then at Google."""

    name = "connections.drive_permission"
    template = Template.CHOOSE
    words = CardWords.OURS
    undated = "The work that needs it goes on without the file, whenever you answer"

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:  # noqa: ARG002
        return None


register_kind(DrivePermissionNeeded())


async def ask_for_permission(
    session: AsyncSession, connection_id: UUID, account: str, permission: Permission, needs: str
) -> None:
    """`needs`: what it is for, after "I need your permission to"."""
    where = f"/settings/connections?open={connection_id}&drive=true"
    payload = ChoosePayload(
        title=f"I need your permission to {needs}",
        line=f"The files of a project are there. In [What I see in Drive]({where}), choose it for {account}, then sign"
        " in to Google again and tick it there.",
        options=[Option(key="done", label="I allowed it"), Option(key="leave", label="Leave it")],
    )
    today = (await database_now(session)).date().isoformat()
    card = RaiseDecision(
        kind=DrivePermissionNeeded.name, matter_key=_matter(connection_id, permission), material=today, payload=payload
    )
    await execute(session, card, actor=Actor.JESS)


async def close_allowed(session: AsyncSession, connection_id: UUID, granted: Collection[Permission]) -> None:
    """The sign-in gives these now."""
    missing = lacking(_IN_DRIVE, granted)
    matters = tuple(_matter(connection_id, each) for each in _IN_DRIVE if each not in missing)
    await execute(session, CloseConnectionCards(matters=matters, why="Drive is allowed now"), actor=Actor.JESS)


def _matter(connection_id: UUID, permission: Permission) -> str:
    return f"{DrivePermissionNeeded.name}:{connection_id}:{permission.value}"
