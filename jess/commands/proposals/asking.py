"""Raising the card of a change only you may make."""

from datetime import timedelta
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.kinds import ApprovalKind
from jess.commands.decisions.raising import approval
from jess.commands.decisions.views import DecisionView, database_now
from jess.commands.layer import Actor, Command, CommandError, execute

# An approval nobody answers is a no after a week
_OPEN_FOR = timedelta(days=7)


class ChangedSinceAskedError(CommandError):
    """What the card was about isn't as it was when Jess asked."""

    code = "changed_since_asked"

    def __init__(self) -> None:
        super().__init__("This changed since I asked, so I left it as it is")


async def propose(
    session: AsyncSession, kind: ApprovalKind, action: Command[Any], about: str, why: dict[str, Any] | None = None
) -> DecisionView | None:
    """
    The card, still open. None when you said no to this very proposal, or let it expire: it isn't asked again.

    `why`: what the card says beside the action (`ApprovalKind.describe_for`).

    One you said yes to is, so call this only for a change that isn't so now: you changed it back since.
    """
    expires_at = await database_now(session) + _OPEN_FOR
    matter_key = f"{kind.name}:{about}"
    raised = approval(kind, action, matter_key=matter_key, expires_at=expires_at, again_after_yes=True, about=why)
    return (await execute(session, raised, actor=Actor.JESS)).value
