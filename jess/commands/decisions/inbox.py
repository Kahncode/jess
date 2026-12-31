"""The Inbox as the app reads it: the open cards, each with what its kind shows beside it (features §9b)."""

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.kinds import KINDS
from jess.commands.decisions.views import DecisionView, Inbox, read_inbox


async def _in_groups(session: AsyncSession) -> Inbox:
    this_week = [kind.name for kind in KINDS.values() if (kind.standing and not kind.by_time) or kind.this_week]
    return await read_inbox(session, this_week)


async def read_inbox_beside(session: AsyncSession) -> Inbox:
    """The open cards by when they are needed, each with what sits beside it."""
    inbox = await _in_groups(session)
    for cards in (inbox.today, inbox.this_week, inbox.no_rush):
        cards[:] = [await with_beside(session, card) for card in cards]
    return inbox


async def in_order(session: AsyncSession) -> list[DecisionView]:
    """The open cards one after the other, as the Inbox lists them, without what sits beside them."""
    inbox = await _in_groups(session)
    return [*inbox.today, *inbox.this_week, *inbox.no_rush]


async def with_beside(session: AsyncSession, card: DecisionView) -> DecisionView:
    kind = KINDS.get(card.kind)
    beside = None if kind is None else await kind.beside(session, card)
    return card if beside is None else card.model_copy(update={"beside": beside})
