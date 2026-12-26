"""
The card of an effect (features §9, §9b), written by code from the effect itself, and what your answer writes.

- A yes makes a grant for exactly this effect, on its target as it was, and the effect waits: 10 seconds when it reaches
  someone else, while Undo takes the yes back. With the tick, it also writes a rule, in the same change set.
- A plain no, or no answer, is kept for this action on this target. A no with a reason isn't: it is a new instruction.
"""

import hashlib
import json
import uuid
from datetime import timedelta
from typing import Any, Self
from uuid import UUID

from sqlalchemy import func, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.beside import AskedIn, EffectBeside
from jess.commands.decisions.effects import ActionRef, close
from jess.commands.decisions.kinds import AnyAnswer, ApprovalKind, register_kind
from jess.commands.decisions.raising import Card, raise_card
from jess.commands.decisions.templates import ApproveAnswer, ApprovePayload, Fact, Template
from jess.commands.decisions.views import Answered, DecisionState, DecisionView, database_now, get_decision, is_due
from jess.commands.effects.actions import EffectRef, Limit, TargetState
from jess.commands.effects.deciding import Asker, Wanted
from jess.commands.effects.journal import wait
from jess.commands.effects.trust import allow
from jess.commands.keys import KeyInAnswerError, find_keys
from jess.commands.layer import Command, CommandError, Done, Executed
from jess.commands.secrets.client import SecretsClient
from jess.db.chat_models import Chat, Message
from jess.db.effect_models import ApprovalGrant, Decline
from jess.db.models import Decision, Space
from jess.db.user import require_user
from jess.jobs import defer_at

# As long as Undo is offered (web/src/shell/undo.tsx)
HOLD = timedelta(seconds=10)
# An approval nobody answers is a no after a week
_OPEN_FOR = timedelta(days=7)
# Past it, as after an outage, Jess asks again
_GOOD_FOR = timedelta(hours=1)
_TEXT = 200
# Each has room of its own: what changed since never hides whom it reaches
_MOST_FACTS, _MOST_CHANGES = 12, 8


class ApproveEffect(Command[UUID]):
    """The yes: what the card was raised with, and once answered, which card it was."""

    command = "effects.approve"
    effect: EffectRef
    target: TargetState | None = None
    # The run that wanted it
    run_id: UUID | None = None
    chat_id: UUID | None = None
    tainted: bool = False
    space_id: UUID
    # None: it was removed since
    space_name: str | None
    # What the checks said, but the safety checker's
    warnings: tuple[str, ...] = ()
    # Why the safety checker had it asked
    doubt: str | None = None
    # What isn't as you approved it, when Jess asks again: "When: Thu 10:00 → Thu 11:00"
    changed: tuple[Fact, ...] = ()
    # Of the answer
    decision_id: UUID | None = None
    dont_ask_again: bool = False

    def wanted(self) -> Wanted:
        asker = Asker(run_id=self.run_id, chat_id=self.chat_id, tainted=self.tainted)
        return Wanted.by(asker, self.effect.build(), self.target)

    @property
    def reasons(self) -> tuple[str, ...]:
        return self.warnings if self.doubt is None else (*self.warnings, self.doubt)

    async def apply(self, session: AsyncSession) -> Done[UUID]:
        from jess.commands.effects.doing import carry_out  # noqa: PLC0415 - which asks again with this module

        if self.decision_id is None:
            raise NotAnsweredError
        wanted, now = self.wanted(), await database_now(session)
        declared, claim = wanted.declared, wanted.claim
        grant = ApprovalGrant(
            id=uuid.uuid7(),
            user_id=await require_user(session),
            decision_id=self.decision_id,
            connection=declared.connection,
            action=claim.action,
            digest=claim.digest,
            target=claim.target,
            target_version=claim.version,
            expires_at=now + _GOOD_FOR,
        )
        session.add(grant)
        await session.flush()
        hold = HOLD if declared.reaches_others else timedelta()
        effect_id = await wait(session, wanted, grant=grant, hold=hold, reasons=self.reasons)
        await defer_at(session, now + hold, carry_out, effect_id=str(effect_id))
        said = wanted.effect.title()
        if self.dont_ask_again and tick_of(self) is not None:
            await allow(session, wanted.effect, declared)
            said += ". Next time I'll just tell you"
        return Done(said, effect_id, space_id=declared.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.effects.examples import example_approval  # noqa: PLC0415 - examples use the commands

        return cls.model_validate(await example_approval(session))


class NotAnsweredError(CommandError):
    code = "not_answered"

    def __init__(self) -> None:
        super().__init__("Only the answer to a card approves this")


class DeclineEffect(Command[None]):
    """A plain no, kept for this action on this target (D16)."""

    command = "effects.decline"
    decision_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        wanted = (await asked_of(session, self.decision_id)).wanted()
        card = await get_decision(session, self.decision_id)
        expired = is_due(card, await database_now(session))
        values = {
            "id": uuid.uuid7(),
            "user_id": await require_user(session),
            "decision_id": self.decision_id,
            "connection": wanted.declared.connection,
            "action": wanted.claim.action,
            "target": wanted.claim.target,
            # The moment itself: what you write after it lifts it, in the same second too, or before its expiry is marked
            "created_at": card.expires_at if expired else func.clock_timestamp(),
        }
        await session.execute(insert(Decline).values(**values))
        said = f"Declined: {wanted.effect.title()}. I won't ask again unless you bring it up"
        return Done(said, None, space_id=wanted.declared.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.effects.examples import example_card  # noqa: PLC0415 - examples use the commands

        return cls(decision_id=(await example_card(session)).id)


async def asked_of(session: AsyncSession, decision_id: UUID) -> ApproveEffect:
    """What the card asks for."""
    row = await get_decision(session, decision_id)
    action = ActionRef.model_validate(row.action).build() if row.action else None
    if not isinstance(action, ApproveEffect):
        raise NotAnsweredError
    return action


def tick_of(asked: ApproveEffect) -> str | None:
    """What "Don't ask again" allows, whole; None: it isn't offered."""
    wanted = asked.wanted()
    effect, recipients = wanted.effect, wanted.declared.recipients
    if asked.reasons or asked.space_name is None or effect.limit is Limit.MONEY:
        return None
    if effect.does_for is not None and recipients:
        said = f"Don't ask again to {effect.does_for} {' and '.join(str(each) for each in recipients)}"
    else:
        said = f"Don't ask again to {effect.does} in {asked.space_name}"
    # Never a limit you can't read whole
    return said if len(said) <= _TEXT else None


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
            facts=[*action.changed[:_MOST_CHANGES], *effect.facts(action.target)[:_MOST_FACTS]],
            warning="\n\n".join(action.reasons) or None,
            tick=tick_of(action),
            yes_label=effect.yes_label,
            no_label=effect.no_label,
        )

    def approved(self, action: Command[Any], card: DecisionView, answer: ApproveAnswer) -> Command[Any]:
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
        if asked.run_id is None or asked.chat_id is None:
            return EffectBeside(asked=None)
        query = (
            select(Message.text, Message.created_at, Chat.title)
            .join(Chat, Chat.id == Message.chat_id)
            .where(Message.run_id == asked.run_id, Message.author == "you")
            .order_by(Message.id.desc())
            .limit(1)
        )
        if (row := (await session.execute(query)).first()) is None:
            return EffectBeside(asked=None)
        return EffectBeside(asked=AskedIn(chat_id=asked.chat_id, title=row.title, text=row.text, at=row.created_at))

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


KIND = register_kind(EffectKind())


def matter_of(wanted: Wanted) -> str:
    """The matter of its card: this action on this target, however it is worded."""
    matter = json.dumps([wanted.declared.connection, wanted.claim.action, wanted.claim.target])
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
    *,
    warnings: tuple[str, ...],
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
        warnings=warnings,
        doubt=doubt,
        changed=changed,
    )
    card = Card(
        KIND.name,
        Template.APPROVE,
        KIND.describe(action).model_dump(mode="json"),
        ActionRef.of(action).model_dump(mode="json"),
        matter_of(wanted),
        hashlib.sha256(f"{wanted.claim.digest}{'|'.join(action.reasons)}".encode()).hexdigest(),
        None,
        None,
        await database_now(session) + _OPEN_FOR,
    )
    return await raise_card(session, card, again_once_closed=True)
