"""The card of an effect as the Inbox and a chat show it (features §9b), raised, and closed with its space."""

import hashlib
import json
from datetime import timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.beside import EffectBeside
from jess.commands.decisions.effects import ActionRef, close
from jess.commands.decisions.kinds import AnyAnswer, ApprovalKind, register_kind
from jess.commands.decisions.message import AskedIn, MessageShown
from jess.commands.decisions.raising import Card, raise_card
from jess.commands.decisions.templates import ApproveAnswer, ApprovePayload, Fact, Template
from jess.commands.decisions.views import Answered, DecisionState, DecisionView, database_now
from jess.commands.effects.actions import EffectRef
from jess.commands.effects.approving import HOLD, ApproveEffect, DeclineEffect, asked_of, tick_of
from jess.commands.effects.checking import Said
from jess.commands.effects.deciding import Wanted
from jess.commands.effects.recipients.beside import recipient_beside
from jess.commands.effects.recipients.saying import (
    large_warning,
    noted,
    yes_label,
)
from jess.commands.keys import KeyInAnswerError, find_keys
from jess.commands.layer import Command, Done, Executed
from jess.commands.secrets.client import SecretsClient
from jess.db.chat_models import Chat, Message
from jess.db.mail_meeting_models import MailMeeting
from jess.db.mail_models import EmailRow
from jess.db.models import Decision, Space

# An approval nobody answers is a no after a week
_OPEN_FOR = timedelta(days=7)
# Each has room of its own: what changed since never hides whom it reaches
_MOST_FACTS, _MOST_CHANGES = 12, 8


class EffectKind(ApprovalKind):
    name = "effects.approve"
    guarded = True

    def describe(self, action: Command[Any]) -> ApprovePayload:
        if not isinstance(action, ApproveEffect):
            msg = f"{self.name} approves an effect"
            raise TypeError(msg)
        effect = action.effect.build()
        return ApprovePayload(
            title=effect.title(),
            facts=[
                *action.changed[:_MOST_CHANGES],
                *noted(effect.facts(action.target)[:_MOST_FACTS], action.checked),
            ],
            warning="\n\n".join(action.said) or None,
            large_warning=large_warning(effect, action.checked),
            tick=tick_of(action),
            yes_label=yes_label(effect, action.checked),
            no_label=action.wanted().declared.asks or effect.no_label,
        )

    def approved(self, action: Command[Any], card: DecisionView, answer: ApproveAnswer) -> Command[Any]:
        if answer.to_usual and isinstance(action, ApproveEffect):
            action = action.readdressed()
        return action.model_copy(update={"decision_id": card.id, "dont_ask_again": bool(answer.dont_ask_again)})

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        declined = isinstance(answer, ApproveAnswer) and not answer.approved and answer.reason is None
        return DeclineEffect(decision_id=card.id) if declined else None

    async def said(self, session: AsyncSession, card: DecisionView, answer: AnyAnswer) -> str | None:  # noqa: ARG002
        """A no with a reason runs no command: its chat takes it from there."""
        revises = isinstance(answer, ApproveAnswer) and answer.reason is not None
        return f"Not as it was: {card.payload.title}. I'm changing it, and will ask again" if revises else None

    async def held(self, session: AsyncSession, card: DecisionView, answer: AnyAnswer) -> int:
        if not (isinstance(answer, ApproveAnswer) and answer.approved):
            return 0
        reaches = (await asked_of(session, card.id)).wanted().declared.reaches_others
        return int(HOLD.total_seconds()) if reaches else 0

    async def beside(self, session: AsyncSession, card: DecisionView) -> EffectBeside:
        """Your last message its run answers: the reason it asks at all."""
        asked = await asked_of(session, card.id)
        effect, recipient = asked.effect.build(), await recipient_beside(session, asked.checked)
        told, message = effect.told(asked.target), None
        if told is not None:
            message = MessageShown(
                draft_id=effect.drafted(),
                to=list(told.to),
                cc=list(told.cc),
                bcc=list(told.bcc),
                subject=told.subject,
                text=told.text,
                files=[each.name for each in told.files],
                link=await effect.page(session),
            )
        email_id = await email_agreed_in(session, card.id)
        if asked.run_id is None or asked.chat_id is None:
            return EffectBeside(asked=None, recipient=recipient, message=message, email_id=email_id)
        query = (
            select(Message.text, Message.created_at, Chat.title)
            .join(Chat, Chat.id == Message.chat_id)
            .where(Message.run_id == asked.run_id, Message.author == "you")
            .order_by(Message.id.desc())
            .limit(1)
        )
        if (row := (await session.execute(query)).first()) is None:
            return EffectBeside(asked=None, recipient=recipient, message=message, email_id=email_id)
        said = AskedIn(chat_id=asked.chat_id, title=row.title, text=row.text, at=row.created_at)
        return EffectBeside(asked=said, recipient=recipient, message=message, email_id=email_id)

    async def carry_out(
        self,
        session: AsyncSession,  # noqa: ARG002
        client: SecretsClient,  # noqa: ARG002
        card: DecisionView,  # noqa: ARG002
        answer: AnyAnswer,
    ) -> Executed[Answered] | None:
        """A key never goes in a reason, which a model reads (D96)."""
        if isinstance(answer, ApproveAnswer) and answer.reason and find_keys(answer.reason):
            raise KeyInAnswerError
        return None


async def email_agreed_in(session: AsyncSession, card_id: UUID) -> UUID | None:
    """The last email of the thread that agreed the meeting the card is for. None: it is for none."""
    query = (
        select(EmailRow.id)
        .join(
            MailMeeting,
            (MailMeeting.connection_id == EmailRow.connection_id) & (MailMeeting.thread_id == EmailRow.thread_id),
        )
        # One that came since is looked at by the next run
        .where(MailMeeting.decision_id == card_id, EmailRow.at <= MailMeeting.seen_at)
        .order_by(EmailRow.at.desc(), EmailRow.id.desc())
        .limit(1)
    )
    return (await session.execute(query)).scalar_one_or_none()


KIND = register_kind(EffectKind())


def matter_of(wanted: Wanted) -> str:
    """The matter of its card: this action on this target, however it is worded."""
    return matter_named(wanted.declared.connection, wanted.claim.action, wanted.claim.target)


def matter_named(connection: str, action: str, target: str) -> str:
    matter = json.dumps([connection, action, target])
    return f"effect:{hashlib.sha256(matter.encode()).hexdigest()}"


async def close_cards_of(session: AsyncSession, space_id: UUID) -> None:
    """Close what is asked in a space about to be removed. It is no answer of yours: Jess may ask where its things go."""
    query = select(Decision).where(Decision.kind == KIND.name, Decision.state == DecisionState.OPEN)
    for row in (await session.execute(query.order_by(Decision.id).with_for_update())).scalars().all():
        if (await asked_of(session, row.id)).space_id == space_id:
            await close(session, row, DecisionState.DISMISSED, None)


async def ask(
    session: AsyncSession,
    wanted: Wanted,
    said: Said,
    *,
    doubt: str | None = None,
    changed: tuple[Fact, ...] = (),
) -> Done[DecisionView | None]:
    """Raise its card, inside a command. One open for this very effect stays as it is."""
    declared, asker = wanted.declared, wanted.asker
    name = (await session.execute(select(Space.name).where(Space.id == declared.space_id))).scalar_one_or_none()
    action = ApproveEffect(
        effect=EffectRef.of(wanted.effect),
        target=wanted.target,
        run_id=asker.run_id,
        chat_id=asker.chat_id,
        tainted=asker.tainted,
        space_id=declared.space_id,
        space_name=name,
        warnings=said.warnings,
        checked=said.checked,
        doubt=doubt,
        changed=changed,
    )
    card = Card(
        KIND.name,
        Template.APPROVE,
        KIND.describe(action).model_dump(mode="json"),
        ActionRef.of(action).model_dump(mode="json"),
        matter_of(wanted),
        hashlib.sha256(
            json.dumps([wanted.claim.digest, action.reasons, KIND.describe(action).model_dump(mode="json")]).encode()
        ).hexdigest(),
        None,
        None,
        await database_now(session) + _OPEN_FOR,
    )
    return await raise_card(session, card, again_once_closed=True)
