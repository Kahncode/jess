"""
The card that offers to stop asking for a kind of work (features §9, D195): once, after five yeses in a row.

Only your answer to it, the tick on an offer's card, or your own change in Settings allows a kind. No run may do either.
"""

from typing import Any, override
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.beside import AllowBeside
from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.task_work import SaidYes
from jess.commands.decisions.templates import ConfirmAnswer, ConfirmPayload, Template
from jess.commands.decisions.views import DecisionView
from jess.commands.effects.actions import OWN
from jess.commands.effects.trust import SetTrustRule
from jess.commands.effects.work_actions import work_action
from jess.commands.layer import Actor, Command, execute
from jess.commands.learning.trusting import ENOUGH_YESES
from jess.commands.work_offers.cards import ALLOW, allow_matter
from jess.commands.work_offers.kinds import level_of, yeses_in_a_row
from jess.db.models import Item, Space
from jess.db.work_offer_models import WorkKind, WorkOffer
from jess.jobs import job
from shared.effect_contract import Level

_MOST_SHOWN = 5


@job(name="work.offer_to_stop_asking")
async def offer_to_stop_asking(session: AsyncSession, kind_id: str) -> None:
    """After a yes, apart from its change set, which can still be undone. Answered, it never comes back by itself."""
    kind = await session.get(WorkKind, UUID(kind_id))
    if kind is None or await level_of(session, kind) is not None:
        return
    if await yeses_in_a_row(session, kind.id) < ENOUGH_YESES:
        return
    payload = ConfirmPayload(
        title=f"Should I {kind.name} without asking?",
        line="You said yes to the last ones. I'd only prepare: what is sent, bought or booked still asks.",
        yes_label="Do it, and tell me",
        no_label="Keep asking me",
    )
    await execute(
        session,
        RaiseDecision(kind=ALLOW, matter_key=allow_matter(kind.space_id, kind.id), payload=payload),
        actor=Actor.JESS,
    )


class WorkAllowed(DecisionKind):
    """A yes writes the rule, as Settings does; a no is kept with the card."""

    name = ALLOW
    template = Template.CONFIRM
    undated = "A suggestion: Jess goes on asking until you say yes"

    @override
    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        if not (isinstance(answer, ConfirmAnswer) and answer.confirmed):
            return None
        _, space_id, kind_id = card.matter_key.split(":")
        return SetTrustRule(
            connection=OWN, action=work_action(UUID(kind_id)), space_id=UUID(space_id), level=Level.TELL
        )

    @override
    async def said(self, session: AsyncSession, card: DecisionView, answer: AnyAnswer) -> str | None:
        kind = await _kind_of(session, card)
        yes = isinstance(answer, ConfirmAnswer) and answer.confirmed
        return f"From now on, I {kind.name} and tell you after" if yes else f"I keep asking before I {kind.name}"

    @override
    async def beside(self, session: AsyncSession, card: DecisionView) -> AllowBeside | None:
        kind = await _kind_of(session, card)
        space = (await session.scalars(select(Space.name).where(Space.id == kind.space_id))).one()
        yeses = await yeses_in_a_row(session, kind.id)
        return AllowBeside(does=kind.name, space=space, yeses=yeses, answers=await _last_yeses(session, kind, yeses))


async def _last_yeses(session: AsyncSession, kind: WorkKind, yeses: int) -> list[SaidYes]:
    query = select(Item.title, WorkOffer.answered_at).join(Item, Item.id == WorkOffer.item_id)
    query = query.where(WorkOffer.kind_id == kind.id, WorkOffer.state == "accepted")
    query = query.order_by(WorkOffer.answered_at.desc()).limit(min(yeses, _MOST_SHOWN))
    return [SaidYes(title=title, at=at) for title, at in (await session.execute(query)).all() if at is not None]


async def _kind_of(session: AsyncSession, card: DecisionView) -> WorkKind:
    """There as long as its card is open: removing its space closes it."""
    return (await session.scalars(select(WorkKind).where(WorkKind.id == UUID(card.matter_key.split(":")[2])))).one()


register_kind(WorkAllowed())
