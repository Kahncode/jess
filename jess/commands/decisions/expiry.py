"""
Expiry: a card past its expiry is closed, and an approval or confirmation counts as no.

An answer checks the expiry itself, so a card is closed the moment it is due. The job `decisions.expire`, queued for
each card's expiry when it is raised, then marks it, and runs what its no runs.
"""

from typing import Self
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.effects import expire
from jess.commands.decisions.views import card_view, database_now, is_due, item_space
from jess.commands.layer import Actor, Command, Done, execute
from jess.db.models import Decision
from jess.jobs import job


class ExpireDecision(Command[None]):
    """Mark the card expired if it is due: nothing when it was answered, dismissed, removed or given more time."""

    command = "decisions.expire"
    decision_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        statement = select(Decision).where(Decision.id == self.decision_id).with_for_update()
        row = (await session.execute(statement)).scalar_one_or_none()
        now = await database_now(session)
        if row is None or not is_due(row, now):
            return Done("Nothing expired", None)
        await expire(session, row, now)
        title = card_view(row, now).payload.title
        return Done(f"Expired: {title}", None, space_id=await item_space(session, row.item_id))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.decisions.examples import example_approval  # noqa: PLC0415 - examples raise cards

        card = await example_approval(session, expired=True)
        return cls(decision_id=card.id)


@job(name="decisions.expire")
async def expire_decision(session: AsyncSession, decision_id: str) -> None:
    await execute(session, ExpireDecision(decision_id=UUID(decision_id)), actor=Actor.SYSTEM)
