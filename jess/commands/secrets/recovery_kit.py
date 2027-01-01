"""
The recovery kit's card (features §4b, tech §2.8): it stays in the Inbox until the current version is saved.

`secrets` keeps the version and knows its check code; the kit itself is only written on the host (D62). So the card
follows what `secrets` says (`follow_kit`): the worker compares them every few seconds, as only the host knows of a new
master key, and a code typed right closes it at once. No answer or dismissal does.
"""

from datetime import UTC, datetime
from typing import Any, Self

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.effects import close
from jess.commands.decisions.kinds import AnyAnswer, CardWords, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import FillInField, FillInPayload, Template
from jess.commands.decisions.views import DecisionState, DecisionView
from jess.commands.layer import Actor, Command, Done, execute
from jess.db.models import Decision
from shared.secrets_contract import RecoveryKit

MATTER = "recovery_kit"


class KitNotSaved(DecisionKind):
    """The app draws it with the command to run on the server, and sends its code to the kit's own route."""

    name = "recovery_kit.save"
    template = Template.FILL_IN
    words = CardWords.OURS
    standing = True
    undated = "Nothing says when the server could be lost: it stays until it is saved"

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:  # noqa: ARG002
        return None


register_kind(KitNotSaved())


class CloseKitCard(Command[None]):
    """The current version is saved: its card has nothing left to ask."""

    command = "recovery_kit.close_card"
    version: int

    async def apply(self, session: AsyncSession) -> Done[None]:
        if (card := await _open_card(session)) is not None:
            await close(session, card, DecisionState.DISMISSED, None)
        return Done(saved_line(self.version), None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        await execute(session, _ask(RecoveryKit(version=1, made_at=datetime.now(UTC), saved_at=None)), actor=Actor.JESS)
        return cls(version=1)


def saved_line(version: int) -> str:
    return f"Kit version {version} is saved"


async def follow_kit(session: AsyncSession, kit: RecoveryKit, *, actor: Actor = Actor.JESS) -> None:
    """Ask for the current version to be saved, or close its card once it is. Nothing when the card says so already."""
    if kit.saved_at is None:
        await execute(session, _ask(kit), actor=actor)
    else:
        await execute(session, CloseKitCard(version=kit.version), actor=actor)


def _ask(kit: RecoveryKit) -> RaiseDecision:
    payload = FillInPayload(
        title="Save your recovery kit",
        line="Without it, your saved connections and keys can't be restored if the server is lost.",
        field=FillInField(label="Check code", kind="text"),
    )
    # With its date: a new vault counts its versions from 1 again
    material = f"{kit.version} {kit.made_at.isoformat()}"
    return RaiseDecision(kind=KitNotSaved.name, matter_key=MATTER, material=material, payload=payload)


async def _open_card(session: AsyncSession) -> Decision | None:
    statement = select(Decision).where(Decision.matter_key == MATTER, Decision.state == DecisionState.OPEN)
    return (await session.execute(statement.with_for_update())).scalar_one_or_none()
