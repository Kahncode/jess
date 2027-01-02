"""
Adding without asking (features §3, §9; tech §2.6): for a source and a kind of thing, in one space, once you allow it.

Outside material earns it only through your answer to the card here, or your own change in Settings, What I can do alone.
Code counts your yeses and raises the card; no command here is one a run may use (`RUN_COMMANDS`).
"""

from typing import Any, Self, override
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.effects import close
from jess.commands.decisions.kinds import AnyAnswer, CardWords, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.task_work import AllowBeside
from jess.commands.decisions.templates import ConfirmAnswer, ConfirmPayload, Template
from jess.commands.decisions.views import DecisionState, DecisionView
from jess.commands.effects.actions import OWN, OWN_ACTIONS, OwnAction
from jess.commands.effects.trust import SetTrustRule
from jess.commands.layer import Actor, Command, execute
from jess.commands.learning.answers import yeses_in_a_row
from jess.db.effect_models import TrustRuleRow
from jess.db.learning_models import ProposalAnswer
from jess.db.models import Decision, Space
from jess.jobs import defer, job
from shared.effect_contract import Level

OFFER = "trust.offer"
ENOUGH_YESES = 5
_SOURCES = {"pasted": "text you paste", "picture": "your pictures", "shared": "what you share", "mail": "your mail"}
_SOURCES |= {"file": "the files you add", "meeting": "the notes of your meetings"}
_KINDS = {
    "task": "tasks",
    "project": "projects",
    "waiting": "things you wait for",
    "someday": "ideas for later",
    "note": "notes",
    # Of a source gone through: what someone claims, for the brain, and what is new on a task there is
    "fact": "facts",
    "update": "updates to your tasks",
}


class Adding(BaseModel):
    """What may be added without asking: things of this kind, from this source, in this space."""

    model_config = ConfigDict(frozen=True)
    space_id: UUID
    source: str
    kind: str

    @property
    def is_known(self) -> bool:
        return self.source in _SOURCES and self.kind in _KINDS

    @property
    def action(self) -> str:
        return f"add.{self.source}.{self.kind}"

    @property
    def does(self) -> str:
        return f"add {_KINDS[self.kind]} from {_SOURCES[self.source]}"

    @property
    def matter_key(self) -> str:
        return f"{OFFER}:{self.space_id}:{self.source}:{self.kind}"

    @classmethod
    def of(cls, matter_key: str) -> Self:
        space_id, source, kind = matter_key.removeprefix(f"{OFFER}:").split(":")
        return cls(space_id=UUID(space_id), source=source, kind=kind)


for _source in _SOURCES:
    for _kind in _KINDS:
        _adding = Adding(space_id=UUID(int=0), source=_source, kind=_kind)
        OWN_ACTIONS[_adding.action] = OwnAction(does=_adding.does)


async def _level(session: AsyncSession, adding: Adding) -> Level | None:
    query = select(TrustRuleRow.level).where(
        TrustRuleRow.connection == OWN,
        TrustRuleRow.action == adding.action,
        TrustRuleRow.space_id == adding.space_id,
        TrustRuleRow.recipient.is_(None),
    )
    level = (await session.execute(query)).scalar_one_or_none()
    return None if level is None else Level(level)


async def adds_alone(session: AsyncSession, adding: Adding) -> bool:
    """You allowed it. Read from your rules alone, never from what a model or a text says."""
    return adding.is_known and await _level(session, adding) in {Level.TELL, Level.SILENT}


async def queue_offer(session: AsyncSession, addings: set[Adding]) -> None:
    """After a yes, a look at whether to offer: apart from its change set, which can still be undone."""
    for each in sorted(addings, key=lambda adding: adding.matter_key):
        await defer(session, offer_trust, matter_key=each.matter_key)


@job(name="trust.offer")
async def offer_trust(session: AsyncSession, matter_key: str) -> None:
    """Offer it once, after enough yeses in a row. Answered or dismissed, it never comes back by itself."""
    adding = Adding.of(matter_key)
    there = (await session.execute(select(Space.id).where(Space.id == adding.space_id))).first()
    if there is None or await _level(session, adding) is not None:
        return
    if await yeses_in_a_row(session, adding.space_id, adding.source, adding.kind) < ENOUGH_YESES:
        return
    payload = ConfirmPayload(
        title=f"Should I {adding.does} without asking?",
        line="You kept the last ones as I found them.",
        yes_label="Add them, and tell me",
        no_label="Keep asking me",
    )
    await execute(session, RaiseDecision(kind=OFFER, matter_key=matter_key, payload=payload), actor=Actor.JESS)


class TrustOffer(DecisionKind):
    """A yes writes the rule, as Settings does; a no is kept with the card."""

    name = OFFER
    template = Template.CONFIRM
    words = CardWords.OURS
    undated = "A suggestion: Jess goes on asking until you say yes"

    @override
    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        if not (isinstance(answer, ConfirmAnswer) and answer.confirmed):
            return None
        adding = Adding.of(card.matter_key)
        return SetTrustRule(connection=OWN, action=adding.action, space_id=adding.space_id, level=Level.TELL)

    @override
    async def said(self, session: AsyncSession, card: DecisionView, answer: AnyAnswer) -> str | None:
        does = Adding.of(card.matter_key).does
        yes = isinstance(answer, ConfirmAnswer) and answer.confirmed
        return f"From now on, I {does} and tell you after" if yes else f"I keep asking before I {does}"

    @override
    async def beside(self, session: AsyncSession, card: DecisionView) -> AllowBeside | None:
        adding = Adding.of(card.matter_key)
        name = (await session.execute(select(Space.name).where(Space.id == adding.space_id))).scalar_one_or_none()
        if name is None:
            return None
        yeses = await yeses_in_a_row(session, adding.space_id, adding.source, adding.kind)
        return AllowBeside(does=adding.does, space=name, yeses=yeses)


register_kind(TrustOffer())


async def forget_space(session: AsyncSession, space_id: UUID) -> None:
    """In the command that removes the space: what was counted for it goes, and what is offered there is closed."""
    await session.execute(delete(ProposalAnswer).where(ProposalAnswer.space_id == space_id))
    query = select(Decision).where(
        Decision.state == DecisionState.OPEN, Decision.matter_key.startswith(f"{OFFER}:{space_id}:", autoescape=True)
    )
    for row in (await session.execute(query.with_for_update())).scalars().all():
        await close(session, row, DecisionState.DISMISSED, None)
