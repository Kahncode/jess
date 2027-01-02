"""
Whether Jess acts, asks or refuses (tech §1.5): the one place that decides, for every run and every effect.

In this order: your no; your trust rule; the rule on tainted runs (D120); then the checks, which can only turn an effect
into a card, and last the safety checker, for one that would reach someone else unseen (`checker`). With no rule, what touches only you and can be undone is done at once by a run that answers your message,
and everything else asks (D119).
"""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Self
from uuid import UUID

from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.effects.actions import Declared, Effect, TargetState
from jess.commands.effects.claims import claim_of
from jess.db.chat_models import Message
from jess.db.effect_models import Decline, TrustRuleRow
from jess.db.fencing import fence_of
from jess.db.routine_models import RoutineRunPart
from jess.db.time_models import Run
from shared.effect_contract import Claim, Level, TrustRule, goes_unseen, rule_for


@dataclass(frozen=True)
class Asker:
    """The run that wants it. One of code outside any run answers nothing of yours."""

    run_id: UUID | None = None
    fence_token: int | None = None
    chat_id: UUID | None = None
    tainted: bool = False
    # The last message of yours it answers
    message_id: UUID | None = None
    message_at: datetime | None = None


@dataclass(frozen=True)
class Wanted:
    """An effect, who wants it, and what it declares of itself."""

    effect: Effect
    target: TargetState | None
    asker: Asker
    declared: Declared
    claim: Claim

    @property
    def matter(self) -> str:
        """What its card and a no are about, with its action."""
        return self.declared.matter or self.claim.target

    @classmethod
    def by(cls, asker: Asker, effect: Effect, target: TargetState | None) -> Self:
        claim = claim_of(effect, target, tainted=asker.tainted, answers_you=asker.message_at is not None)
        return cls(effect, target, asker, effect.declare(target), claim)


@dataclass(frozen=True)
class Verdict:
    does: Literal["act", "ask", "refuse"]
    # What allows it without a card, for Activity
    by: Literal["message", "rule"] | None = None
    rule: TrustRule | None = None


def decide(claim: Claim, connection: str, rules: Sequence[TrustRule], *, declined: bool) -> Verdict:
    """`declined`: you said no to this action on this target, and wrote nothing since that this run answers."""
    if declined:
        return Verdict("refuse")
    if not goes_unseen(rules, connection, claim):
        return Verdict("ask")
    rule = rule_for(rules, connection, claim)
    return Verdict("act", "message" if rule is None else "rule", rule)


# A check reads the effect and gives the warning its card shows, or None. It can't allow anything
type Check = Callable[[AsyncSession, Wanted], Awaitable[str | None]]
CHECKS: list[Check] = []


def register_check(check: Check) -> Check:
    """Run it on every effect not refused, in the order they are registered (tech §1.5)."""
    CHECKS.append(check)
    return check


async def warnings_of(session: AsyncSession, wanted: Wanted) -> tuple[str, ...]:
    found = [await check(session, wanted) for check in CHECKS]
    return tuple(each for each in found if each)


async def asker_of(session: AsyncSession) -> Asker:
    """The run whose transaction this is, as the database says: nothing of it comes from the model."""
    if (fence := fence_of(session)) is None:
        return Asker()
    chat = func.coalesce(Run.chat_id, Run.works_for_id).label("chat_id")
    run = (await session.execute(select(Run.trigger, chat, Run.tainted).where(Run.id == fence.run_id))).one()
    asker = Asker(fence.run_id, fence.token, run.chat_id, run.tainted)
    if run.trigger != "chat":
        return asker
    # The first of a part of a routine is its name, by code: it asks for nothing
    before = aliased(Message)
    first = ~exists().where(before.chat_id == Message.chat_id, before.id < Message.id)
    opens_part = first & exists().where(RoutineRunPart.chat_id == Message.chat_id)
    yours = Message.author == "you", ~opens_part
    written = select(Message.id, Message.created_at).where(Message.run_id == fence.run_id, *yours)
    last = (await session.execute(written.order_by(Message.created_at.desc(), Message.id.desc()).limit(1))).first()
    return (
        asker if last is None else Asker(fence.run_id, fence.token, run.chat_id, run.tainted, last.id, last.created_at)
    )


async def is_declined(session: AsyncSession, wanted: Wanted) -> bool:
    asker, claim = wanted.asker, wanted.claim
    noes = select(Decline.created_at).where(
        Decline.connection == wanted.declared.connection,
        Decline.action == claim.action,
        Decline.target == wanted.matter,
    )
    last = (await session.execute(noes.order_by(Decline.created_at.desc()).limit(1))).scalar_one_or_none()
    return last is not None and (asker.message_at is None or asker.message_at <= last)


async def rules_of(session: AsyncSession) -> dict[UUID, TrustRule]:
    rows = (await session.execute(select(TrustRuleRow).order_by(TrustRuleRow.id))).scalars()
    return {
        row.id: TrustRule(
            connection=row.connection,
            action=row.action,
            space=row.space_id,
            recipient=row.recipient,
            level=Level(row.level),
        )
        for row in rows
    }
