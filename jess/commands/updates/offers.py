"""
Updates that ask first (tech §1.10): the version the updater offers, its card, and the answer the updater reads.

The updater offers a version only once its image's signature is checked. The card is written by code from the offer
alone: "Install it tonight" is a yes for that version and that image, and nothing else; "Skip this version" marks it
skipped. One card for every version: a newer offer takes the open card's place, as a new version of it, so an answer
to the old one is refused, and a closed card's yes stays with its own offer. No answer means the version waits: a card
that expires leaves its offer unanswered.
"""

import uuid
from datetime import timedelta
from enum import StrEnum
from typing import Annotated, Any, Self
from uuid import UUID

from pydantic import BaseModel, StringConstraints
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.effects import ActionRef
from jess.commands.decisions.kinds import AnyAnswer, ApprovalKind, CardWords, register_kind
from jess.commands.decisions.raising import approval
from jess.commands.decisions.templates import ApproveAnswer, ApprovePayload, Fact
from jess.commands.decisions.views import DecisionState, DecisionView, database_now, get_decision
from jess.commands.layer import Actor, Command, Done, NotFoundError, execute
from jess.db.update_models import IMAGE, NOTES_LENGTH, UpdateOffer
from jess.db.user import require_user

# One card for every version offered
MATTER_KEY = "update"
# No answer means the version waits: the card stays this long, and its expiry answers nothing
CARD_KEPT = timedelta(days=365)

Version = Annotated[str, StringConstraints(pattern=r"^\d+\.\d+\.\d+$", max_length=64)]
RunningVersion = Annotated[str, StringConstraints(pattern=r"^[0-9A-Za-z.+-]{1,64}$")]
Image = Annotated[str, StringConstraints(pattern=IMAGE, max_length=500)]
Notes = Annotated[str, StringConstraints(max_length=NOTES_LENGTH)]


class UpdateAnswer(StrEnum):
    INSTALL = "install"
    SKIP = "skip"


class OfferView(BaseModel):
    id: UUID
    version: str
    image: str
    answer: UpdateAnswer | None
    # The card it is asked with, when this offer raised or changed it
    decision_id: UUID | None


class OfferNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such update offer")


async def _offer(session: AsyncSession, offer_id: UUID) -> UpdateOffer:
    statement = select(UpdateOffer).where(UpdateOffer.id == offer_id).with_for_update()
    row = (await session.execute(statement)).scalar_one_or_none()
    if row is None:
        raise OfferNotFoundError
    return row


async def _answer(session: AsyncSession, offer_id: UUID, answer: UpdateAnswer) -> UpdateOffer:
    row = await _offer(session, offer_id)
    if row.answer != answer:
        await session.execute(update(UpdateOffer).where(UpdateOffer.id == offer_id).values(answer=answer.value))
        await session.refresh(row)
    return row


class InstallUpdate(Command[None]):
    """The card's yes: this offer, its version and image alone, installs in the next update window."""

    command = "updates.install"
    offer_id: UUID
    version: Version
    running_version: RunningVersion

    async def apply(self, session: AsyncSession) -> Done[None]:
        await _answer(session, self.offer_id, UpdateAnswer.INSTALL)
        return Done(f"{self.version} installs tonight", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        offer = (await execute(session, await OfferUpdate.example(session), actor=Actor.SYSTEM)).value
        return cls(offer_id=offer.id, version=offer.version, running_version="0.14.0")


class SkipUpdate(Command[None]):
    """The card's no: the version it offers is skipped, and the updater asks about the next one."""

    command = "updates.skip"
    decision_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        card = await get_decision(session, self.decision_id)
        action = ActionRef.model_validate(card.action).build() if card.action else None
        if not isinstance(action, InstallUpdate):
            raise OfferNotFoundError
        await _answer(session, action.offer_id, UpdateAnswer.SKIP)
        return Done(f"Skipped {action.version}. I'll ask about the next one.", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        offer = (await execute(session, await OfferUpdate.example(session), actor=Actor.SYSTEM)).value
        if offer.decision_id is None:
            msg = "A new offer is always asked about"
            raise RuntimeError(msg)
        return cls(decision_id=offer.decision_id)


class UpdateKind(ApprovalKind):
    name = "updates.install"
    words = CardWords.OURS
    undated = "The release you have goes on until you say yes"

    def describe(self, action: Command[Any]) -> ApprovePayload:
        if not isinstance(action, InstallUpdate):
            msg = f"{self.name} approves installing an update"
            raise TypeError(msg)
        facts = [
            Fact(label="Version", value=f"{action.version}. You have {action.running_version}"),
            Fact(label="From", value="My own releases, signature checked"),
            Fact(label="When", value="Tonight. About 2 min away"),
            Fact(label="If it fails", value=f"Back to {action.running_version}, nothing lost"),
        ]
        return ApprovePayload(
            title="Install this update", facts=facts, yes_label="Install it tonight", no_label="Skip this version"
        )

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        # A no you gave skips the version; a card that expired answers nothing, so the version still waits
        if isinstance(answer, ApproveAnswer) and not answer.approved and card.state is DecisionState.OPEN:
            return SkipUpdate(decision_id=card.id)
        return None


UPDATE_KIND = register_kind(UpdateKind())


class OfferUpdate(Command[OfferView]):
    """
    A verified version the updater offers, by its exact image: recorded once, and asked about on the update card.

    Offered again, it changes nothing; a new image for the same version is a new offer, which a yes to the old one
    doesn't cover.
    """

    command = "updates.offer"
    version: Version
    image: Image
    running_version: RunningVersion
    notes: Notes = ""

    async def apply(self, session: AsyncSession) -> Done[OfferView]:
        statement = select(UpdateOffer).where(UpdateOffer.version == self.version, UpdateOffer.image == self.image)
        row = (await session.execute(statement.with_for_update())).scalar_one_or_none()
        if row is None:
            offer_id = uuid.uuid7()
            values = self.model_dump()
            await session.execute(
                insert(UpdateOffer).values(id=offer_id, user_id=await require_user(session), **values)
            )
            row = await _offer(session, offer_id)
        action = InstallUpdate(offer_id=row.id, version=row.version, running_version=row.running_version)
        expires_at = await database_now(session) + CARD_KEPT
        raised = await approval(UPDATE_KIND, action, matter_key=MATTER_KEY, expires_at=expires_at).apply(session)
        view = OfferView(
            id=row.id,
            version=row.version,
            image=row.image,
            answer=UpdateAnswer(row.answer) if row.answer else None,
            decision_id=raised.value.id if raised.value else None,
        )
        return Done(f"Asked whether to install {self.version}", view)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:  # noqa: ARG003
        return cls(version="0.15.0", image=f"ghcr.io/kahncode/jess@sha256:{'1' * 64}", running_version="0.14.0")


async def read_answer(session: AsyncSession, version: str, image: str) -> UpdateAnswer | None:
    """The answer to the offer of this version with this image; None while it waits. Raise when it was never offered."""
    statement = select(UpdateOffer.answer).where(UpdateOffer.version == version, UpdateOffer.image == image)
    found = (await session.execute(statement)).first()
    if found is None:
        raise OfferNotFoundError
    return UpdateAnswer(found[0]) if found[0] else None
