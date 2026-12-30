"""
What your answer to the card of an effect writes (features §9, §9b). The card itself is in `cards`.

- A yes makes a grant for exactly this effect, on its target as it was, and the effect waits: 10 seconds when it reaches
  someone else, while Undo takes the yes back. With the tick, it also writes a rule, in the same change set.
- A plain no, or no answer, is kept for this action on this target. A no with a reason isn't: it is a new instruction.
"""

import uuid
from datetime import timedelta
from typing import Self
from uuid import UUID

from sqlalchemy import func, insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.effects import ActionRef
from jess.commands.decisions.templates import Fact
from jess.commands.decisions.views import database_now, get_decision, is_due
from jess.commands.effects.actions import EffectRef, TargetState
from jess.commands.effects.deciding import Asker, Wanted
from jess.commands.effects.journal import wait
from jess.commands.effects.recipients.findings import CheckedAddress
from jess.commands.effects.recipients.saying import (
    journal_lines,
    others_warned,
    readdressed,
)
from jess.commands.effects.trust import allow
from jess.commands.layer import Command, CommandError, Done
from jess.db.effect_models import ApprovalGrant, Decline
from jess.db.user import require_user
from jess.jobs import defer_at
from shared.effect_contract import Level

# As long as Undo is offered (web/src/shell/undo.tsx)
HOLD = timedelta(seconds=10)
# Past it, as after an outage, Jess asks again
_GOOD_FOR = timedelta(hours=1)
_TEXT = 200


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
    # What was found of the recipients
    checked: tuple[CheckedAddress, ...] = ()
    # Why the safety checker had it asked
    doubt: str | None = None
    # What isn't as you approved it, when Jess asks again: "When: Thu 10:00 → Thu 11:00"
    changed: tuple[Fact, ...] = ()
    # Of the answer
    decision_id: UUID | None = None
    dont_ask_again: bool = False
    # To the address you know instead: it isn't the action the card showed any more, so it is checked again
    to_usual: bool = False

    def wanted(self) -> Wanted:
        asker = Asker(run_id=self.run_id, chat_id=self.chat_id, tainted=self.tainted)
        return Wanted.by(asker, self.effect.build(), self.target)

    @property
    def said(self) -> tuple[str, ...]:
        """In the small warning, under the large one if there is one."""
        doubt = () if self.doubt is None else (self.doubt,)
        return (*self.warnings, *others_warned(self.checked), *doubt)

    @property
    def reasons(self) -> tuple[str, ...]:
        """For the journal: all you said yes to."""
        doubt = () if self.doubt is None else (self.doubt,)
        return (*self.warnings, *journal_lines(self.checked), *doubt)

    def readdressed(self) -> Self:
        """The same, to the usual address. As it is when it can't be, which no card offers."""
        effect = readdressed(self.effect.build(), self.checked)
        if effect is None:
            raise NotAnsweredError
        return self.model_copy(update={"effect": EffectRef.of(effect), "checked": (), "to_usual": True})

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
            recipient_findings=[each.model_dump(mode="json") for each in self.checked],
            expires_at=now + _GOOD_FOR,
        )
        session.add(grant)
        await session.flush()
        hold = HOLD if declared.reaches_others else timedelta()
        effect_id = await wait(session, wanted, grant=grant, hold=hold, reasons=self.reasons, checked=self.checked)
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
        await wanted.effect.declined(session, self.decision_id)
        said = f"Declined: {wanted.effect.title()}. I won't ask again unless you bring it up"
        return Done(said, None, space_id=wanted.declared.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.effects.examples import example_card  # noqa: PLC0415 - examples use the commands

        return cls(decision_id=(await example_card(session)).id)


async def asked_of(session: AsyncSession, decision_id: UUID) -> ApproveEffect:
    """What the card asks for, or what you said yes to in its place."""
    row = await get_decision(session, decision_id)
    action = ActionRef.model_validate(row.action).build() if row.action else None
    if not isinstance(action, ApproveEffect):
        raise NotAnsweredError
    return action.readdressed() if (row.answer or {}).get("to_usual") else action


def tick_of(asked: ApproveEffect) -> str | None:
    """What "Don't ask again" allows, whole; None: it isn't offered."""
    wanted = asked.wanted()
    effect, recipients = wanted.effect, wanted.declared.recipients
    if wanted.declared.asks or asked.reasons or asked.space_name is None or effect.limit.ceiling is Level.ASK:
        return None
    if effect.does_for is not None and recipients:
        said = f"Don't ask again to {effect.does_for} {' and '.join(str(each) for each in recipients)}"
    else:
        said = f"Don't ask again to {effect.allows()} in {asked.space_name}"
    # Never a limit you can't read whole
    return said if len(said) <= _TEXT else None
