"""
The cards of reminders whose item ends (features §3): they leave the Inbox in the change set that finishes or drops it.

An item opened again gets back a card that was still waiting. Its empty `material` tells it from one you answered or
dismissed: no reminder comes with that, and the moment it came for is its `decide_by`. Reminders still to come need
nothing here: the database gives them no wake while their item is done or dropped.
"""

from collections.abc import Collection
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.effects import close
from jess.commands.decisions.views import DecisionState
from jess.commands.items.common import OPEN_STATUSES
from jess.commands.reminders.commands import KIND, matter_key
from jess.db.models import Decision, Item
from jess.db.reminder_models import Reminder

_ENDED = ""


async def close_cards(session: AsyncSession, item_ids: Collection[UUID]) -> None:
    """In a command that finishes or drops these items."""
    reminders = select(Reminder.id).where(Reminder.item_id.in_(item_ids))
    closed = await _close(session, (await session.execute(reminders)).scalars().all())
    await session.execute(update(Decision).where(Decision.id.in_(closed)).values(material=_ENDED))


async def close_occurrence(session: AsyncSession, occurrence_id: UUID) -> None:
    """In a command that finishes this occurrence: a reminder that came for it doesn't come again for it either."""
    came = update(Reminder).where(Reminder.occurrence_id == occurrence_id).values(snoozed_until=None)
    await _close(session, (await session.execute(came.returning(Reminder.id))).scalars().all())


async def open_again(session: AsyncSession, item_ids: Collection[UUID]) -> None:
    """In a command that opens these items again: the cards that were waiting when they ended, if still to be asked."""
    reminders = (
        select(Reminder.id)
        .join(Item, Item.id == Reminder.item_id)
        .where(Item.id.in_(item_ids), Item.status.in_(OPEN_STATUSES))
    )
    keys = [matter_key(each) for each in (await session.execute(reminders)).scalars()]
    query = select(Decision).where(
        Decision.kind == KIND,
        Decision.matter_key.in_(keys),
        Decision.state == DecisionState.DISMISSED,
        Decision.material == _ENDED,
    )
    for card in (await session.execute(query.with_for_update())).scalars().all():
        assert card.decide_by is not None  # noqa: S101 - a reminder's card always has its moment
        values = {"state": DecisionState.OPEN.value, "material": card.decide_by.isoformat()}
        await session.execute(
            update(Decision).where(Decision.id == card.id).values(**values, version=Decision.version + 1)
        )


async def _close(session: AsyncSession, reminder_ids: Collection[UUID]) -> list[UUID]:
    keys = [matter_key(each) for each in reminder_ids]
    query = select(Decision).where(Decision.matter_key.in_(keys), Decision.state == DecisionState.OPEN)
    cards = (await session.execute(query.with_for_update())).scalars().all()
    for card in cards:
        await close(session, card, DecisionState.DISMISSED, None)
    return [card.id for card in cards]
