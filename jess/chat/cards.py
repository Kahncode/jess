"""
The Inbox cards talked about in a chat (features §9a, D194): the one it was opened on, then the next ones.

Code opens the chat and moves it on, and calls no model. The card in hand is the first of the chat's that is still open,
so undoing an answer brings its card back by itself. Once none is, the next open card of the Inbox joins, whatever closed
the last one: an answer here or in the Inbox, its expiry, a job. A chat a card from outside words was in stays tainted.
"""

import uuid
from typing import Any
from uuid import UUID

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.chat.changed import approvals_of
from jess.chat.store import link_items, lock_chat
from jess.commands.decisions.inbox import in_order, with_beside
from jess.commands.decisions.kinds import KINDS, CardWords
from jess.commands.decisions.views import (
    DecisionState,
    DecisionView,
    StaleDecisionError,
    card_view,
    database_now,
    get_decision,
)
from jess.commands.followers import follow_tables
from jess.commands.injection.origins import outside_items
from jess.commands.runs.questions import asked_in
from jess.db.chat_models import Chat, ChatCard
from jess.db.item_models import Item, ItemLink
from jess.db.mcp_models import FoundRow
from jess.db.models import Decision
from jess.db.time_models import Run
from jess.db.user import require_user
from jess.tools.loaded import loaded_in


async def open_about(session: AsyncSession, decision_id: UUID) -> UUID:
    """The chat this card is in, or a new one with it. Refused for a card closed before anything was said about it."""
    # Until the transaction ends: two presses open one chat
    row = await get_decision(session, decision_id, lock=True)
    first = select(ChatCard.chat_id).where(ChatCard.decision_id == decision_id).order_by(ChatCard.id).limit(1)
    if (known := (await session.execute(first)).scalar_one_or_none()) is not None:
        return known
    card = card_view(row, await database_now(session))
    if card.state is not DecisionState.OPEN:
        raise StaleDecisionError(card.state.value, card)
    chat = Chat(id=uuid.uuid7(), user_id=await require_user(session), title=card.payload.title)
    session.add(chat)
    await session.flush()
    await _bring(session, chat.id, card)
    return chat.id


async def _bring(session: AsyncSession, chat_id: UUID, card: DecisionView) -> None:
    values = {"id": uuid.uuid7(), "user_id": await require_user(session), "chat_id": chat_id, "decision_id": card.id}
    await session.execute(insert(ChatCard).values(**values))
    if card.item_id is not None:
        await link_items(session, chat_id, [card.item_id])
    if await is_outside(session, await with_beside(session, card)):
        # Nothing was said: it keeps its place in the list
        await session.execute(update(Chat).where(Chat.id == chat_id).values(tainted=True))


async def with_named(session: AsyncSession, card: DecisionView) -> DecisionView:
    """To judge it by the items it names: a closed card says them in its text, but only what is beside it has their ids."""
    kind = KINDS.get(card.kind)
    by_items = kind is not None and kind.words is CardWords.ITEMS
    return await with_beside(session, card) if by_items and card.beside is None else card


async def is_outside(session: AsyncSession, card: DecisionView) -> bool:
    """
    Whether some of its words, of what is beside it or of its item may be someone else's. When in doubt, they are.

    Give it with what is beside it, or `with_named`.
    """
    named = {card.item_id} if card.item_id else set[UUID]()
    if await outside_items(session, named, named):
        return True
    kind = KINDS.get(card.kind)
    match kind.words if kind else CardWords.OUTSIDE:
        case CardWords.OURS:
            return False
        case CardWords.RUN:
            return await _run_is_tainted(session, card.id)
        case CardWords.ITEMS:
            return bool(await outside_items(session, await _with_those_around(session, loaded_in(card).items)))
        case CardWords.OUTSIDE:
            return True


async def _run_is_tainted(session: AsyncSession, decision_id: UUID) -> bool:
    row = await get_decision(session, decision_id)
    asked: dict[str, Any] = row.about or (row.action or {}).get("arguments") or {}
    if asked.get("tainted") or not asked.get("run_id"):
        return True
    query = select(Run.tainted).where(Run.id == UUID(asked["run_id"]))
    return (await session.execute(query)).scalar_one_or_none() is not False


async def _with_those_around(session: AsyncSession, items: set[UUID]) -> set[UUID]:
    """With their projects, and the tasks they come after: a card names those too."""
    parents = select(Item.parent_id).where(Item.id.in_(items), Item.parent_id.is_not(None))
    before = select(ItemLink.from_item_id).where(ItemLink.to_item_id.in_(items), ItemLink.kind == "blocks")
    around = [(await session.execute(query)).scalars() for query in (parents, before)]
    return items.union(*((each for each in found if each is not None) for found in around))


async def follow_cards(session: AsyncSession) -> None:
    """Whatever closed the card a chat had in hand: the next one follows. One that opened again is waited for."""
    is_open = func.coalesce(Decision.state == DecisionState.OPEN, False)
    changed = select(ChatCard.chat_id).outerjoin(Decision, Decision.id == ChatCard.decision_id)
    moved = changed.where(ChatCard.waits != is_open).distinct().order_by(ChatCard.chat_id)
    for chat_id in (await session.execute(moved)).scalars().all():
        # Two cards closed at once: the second to come sees both
        await lock_chat(session, chat_id)
        closed = await _look_again(session, chat_id)
        if closed and (card := await _next_card(session, chat_id)) is not None:
            await _bring(session, chat_id, card)


async def _look_again(session: AsyncSession, chat_id: UUID) -> bool:
    """Whether a card closed, and none is left open in the chat."""
    query = (
        select(ChatCard.id, ChatCard.waits, Decision.state)
        .outerjoin(Decision, Decision.id == ChatCard.decision_id)
        .where(ChatCard.chat_id == chat_id)
    )
    closed, left = False, False
    for card_id, waited, state in (await session.execute(query)).all():
        waits = state == DecisionState.OPEN
        closed, left = closed or (waited and not waits), left or waits
        if waited != waits:
            await session.execute(update(ChatCard).where(ChatCard.id == card_id).values(waits=waits))
    return closed and not left


async def _next_card(session: AsyncSession, chat_id: UUID) -> DecisionView | None:
    """
    The Inbox's first that wasn't in this chat. What the chat's own turns ask or found to connect is in it already.

    One that no answer closes comes last: the others would wait behind it.
    """
    here = select(ChatCard.decision_id).where(ChatCard.chat_id == chat_id, ChatCard.decision_id.is_not(None))
    found = select(FoundRow.decision_id).where(FoundRow.chat_id == chat_id, FoundRow.decision_id.is_not(None))
    shown = or_(
        Decision.id.in_(here), asked_in(chat_id), Decision.id.in_(approvals_of(chat_id)), Decision.id.in_(found)
    )
    query = select(Decision.id).where(shown)
    known = set((await session.execute(query)).scalars())
    left = [card for card in await in_order(session) if card.id not in known]
    return min(left, key=lambda card: (kind := KINDS.get(card.kind)) is not None and kind.standing, default=None)


async def read_cards(session: AsyncSession, chat_id: UUID) -> list[DecisionView]:
    """Those closed, in the order they came, then the one in hand, with what is beside it. Empty: it is about none."""
    query = (
        select(Decision)
        .join(ChatCard, and_(ChatCard.decision_id == Decision.id, ChatCard.chat_id == chat_id))
        .order_by(ChatCard.id)
        .execution_options(populate_existing=True)
    )
    now = await database_now(session)
    cards = [card_view(row, now) for row in (await session.execute(query)).scalars()]
    in_hand = next((card for card in cards if card.state is DecisionState.OPEN), None)
    closed = [card for card in cards if card.state is not DecisionState.OPEN]
    return closed if in_hand is None else [*closed, await with_beside(session, in_hand)]


async def has_card_in_hand(session: AsyncSession, chat_id: UUID) -> bool:
    query = (
        select(Decision.id)
        .join(ChatCard, ChatCard.decision_id == Decision.id)
        .where(ChatCard.chat_id == chat_id, Decision.state == DecisionState.OPEN)
        .where(func.coalesce(Decision.expires_at > func.now(), True))
        .limit(1)
    )
    return (await session.execute(query)).first() is not None


follow_tables({"decisions"}, follow_cards)
