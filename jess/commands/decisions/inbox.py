"""The Inbox as the app reads it: the open cards, each with what its kind shows beside it (features §9b)."""

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.kinds import KINDS
from jess.commands.decisions.views import Inbox, read_inbox


async def read_inbox_beside(session: AsyncSession) -> Inbox:
    """The open cards by when they are needed, each with what sits beside it."""
    this_week = [kind.name for kind in KINDS.values() if (kind.standing and not kind.by_time) or kind.this_week]
    inbox = await read_inbox(session, this_week)
    for cards in (inbox.today, inbox.this_week, inbox.no_rush):
        for index, card in enumerate(cards):
            if (kind := KINDS.get(card.kind)) is not None and (beside := await kind.beside(session, card)) is not None:
                cards[index] = card.model_copy(update={"beside": beside})
    return inbox
