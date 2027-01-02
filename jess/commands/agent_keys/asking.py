"""
What an agent whose key isn't trusted added waits for your yes (tech §1.20): one card for each agent and space.

Its items are candidates, which no plan places, until you keep them. A yes keeps only those the card was raised with:
one added since changes it.
"""

from datetime import timedelta
from hashlib import sha256
from typing import Any, Self, override
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.agent_keys.views import names_of
from jess.commands.decisions.beside import AgentBeside
from jess.commands.decisions.effects import close
from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ConfirmAnswer, ConfirmPayload, Template
from jess.commands.decisions.views import DecisionState, DecisionView, database_now
from jess.commands.followers import follow_tables
from jess.commands.items.common import OPEN_STATUSES, ItemRef, items_word
from jess.commands.items.lifecycle import Drop
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.planning.arriving import look_again
from jess.db.agent import agent_of
from jess.db.models import Decision, Item, Space

KIND = "agents.added"
_WITHIN = timedelta(days=2)
_TITLE_LENGTH = 120


def _matter(key_id: UUID, space_id: UUID) -> str:
    return f"agent:{key_id}:{space_id}"


def _of(matter_key: str) -> tuple[UUID, UUID]:
    _, key_id, space_id = matter_key.split(":")
    return UUID(key_id), UUID(space_id)


async def _waiting(session: AsyncSession, key_id: UUID, space_id: UUID) -> list[ItemRef]:
    """What it added there and you didn't answer, the oldest first."""
    query = select(Item.id, Item.title).where(
        Item.origin_kind == "agent",
        Item.origin_ref == key_id,
        Item.space_id == space_id,
        Item.state == "candidate",
        Item.status.in_(OPEN_STATUSES),
    )
    return [ItemRef(id=item_id, title=title) for item_id, title in await session.execute(query.order_by(Item.id))]


async def ask_to_keep(session: AsyncSession, key_id: UUID, space_id: UUID) -> None:
    """
    The one card for what waits there, in a change set of its own: undoing what was added leaves the rest asked.

    What waits has no answer yet, so a card that closed when nothing waited, as when it was done, opens again.
    """
    waiting = await _waiting(session, key_id, space_id)
    if not waiting:
        return
    name = (await names_of(session, {key_id}))[key_id]
    space = (await session.execute(select(Space.name).where(Space.id == space_id))).scalar_one()
    ids = [str(each.id) for each in waiting]
    matter = _matter(key_id, space_id)
    asked = select(Decision.id).where(Decision.matter_key == matter, Decision.state == DecisionState.OPEN)
    card = RaiseDecision(
        kind=KIND,
        matter_key=matter,
        material=sha256("".join(ids).encode()).hexdigest(),
        payload=ConfirmPayload(
            title=f"Keep what {name} added to {space}?"[:_TITLE_LENGTH], yes_label="Keep", no_label="Leave out"
        ),
        decide_by=await database_now(session) + _WITHIN,
        about={"item_ids": ids},
        again=(await session.execute(asked)).first() is None,
    )
    await execute(session, card, actor=Actor.JESS)


async def ask_about(session: AsyncSession, item_id: UUID) -> None:
    """The card for this item, if an agent added it and it waits for your yes."""
    query = select(Item.origin_ref, Item.space_id).where(
        Item.id == item_id, Item.origin_kind == "agent", Item.state == "candidate"
    )
    for key_id, space_id in (await session.execute(query)).all():
        if key_id is not None:
            await ask_to_keep(session, key_id, space_id)


async def _close_over(session: AsyncSession) -> None:
    """Nothing waits any more: you undid it, dropped it or answered on its page."""
    query = select(Decision).where(Decision.kind == KIND, Decision.state == DecisionState.OPEN)
    agent = agent_of(session)
    for card in (await session.scalars(query)).all():
        key_id, space_id = _of(card.matter_key)
        # An agent's transaction doesn't see what waits elsewhere
        if (agent is None or space_id in agent.space_ids) and not await _waiting(session, key_id, space_id):
            await close(session, card, DecisionState.DISMISSED, None)


follow_tables({"items"}, _close_over)


class AnswerAdded(Command[None]):
    """
    Your answer to the card: what it listed is yours from now on, or dropped.

    Only what it listed, as `about` kept it: an agent that adds more changes the card, and an answer to the one before
    is refused.
    """

    command = "agents.answer_added"
    decision_id: UUID
    keep: bool
    left_out: tuple[UUID, ...] = ()

    async def apply(self, session: AsyncSession) -> Done[None]:
        card = (await session.execute(select(Decision).where(Decision.id == self.decision_id))).scalar_one()
        kept: list[UUID] = []
        dropped: list[UUID] = []
        for each in await _waiting(session, *_of(card.matter_key)):
            if each.id in _listed(card):
                (kept if self.keep and each.id not in self.left_out else dropped).append(each.id)
        await session.execute(update(Item).where(Item.id.in_(kept)).values(state="active"))
        for item_id in kept:
            await look_again(session, item_id)
        for item_id in dropped:
            await Drop(item_id=item_id).apply(session)
        said = [f"{verb} {items_word(len(ids))}" for verb, ids in (("Kept", kept), ("Left out", dropped)) if ids]
        return Done(". ".join(said) or "Nothing was waiting", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.agent_keys.changing import example_added  # noqa: PLC0415 - it adds an item to ask about

        item = await example_added(session)
        assert item.origin_ref is not None  # noqa: S101 - its key's
        await ask_to_keep(session, item.origin_ref, item.space_id)
        query = select(Decision.id).where(Decision.matter_key == _matter(item.origin_ref, item.space_id))
        return cls(decision_id=(await session.execute(query)).scalar_one(), keep=True)


def _listed(card: Decision) -> set[UUID]:
    return {UUID(each) for each in (card.about or {})["item_ids"]}


class AgentAdded(DecisionKind):
    """A yes keeps what the card listed, but what you left out; a no drops it all."""

    name = KIND
    own_times = ("decide_by",)
    template = Template.CONFIRM
    stays = True

    @override
    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        keep = isinstance(answer, ConfirmAnswer) and answer.confirmed
        left_out = (answer.left_out or ()) if isinstance(answer, ConfirmAnswer) else ()
        return AnswerAdded(decision_id=card.id, keep=keep, left_out=left_out)

    @override
    async def beside(self, session: AsyncSession, card: DecisionView) -> AgentBeside | None:
        key_id, space_id = _of(card.matter_key)
        items = await _waiting(session, key_id, space_id)
        name = (await names_of(session, {key_id})).get(key_id)
        return None if name is None or not items else AgentBeside(key_id=key_id, name=name, items=items)


register_kind(AgentAdded())
