"""Closing the cards about the plan. Apart from `cards`, as the commands that settle a task call it."""

from collections.abc import Collection
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.effects import close
from jess.commands.decisions.views import DecisionState
from jess.db.models import Decision

# A task's one matter: it, then the task
TASK = "plan.task:"
# The other: what is in the way of one put off three times (D159)
IN_THE_WAY = "plan.in_the_way:"


async def close_open(session: AsyncSession, matters: Collection[str], *, over: bool = False) -> int:
    """`over`: there is nothing to ask any more, so if there is again, it is asked again."""
    if not matters:
        return 0
    query = select(Decision).where(Decision.matter_key.in_(matters), Decision.state == DecisionState.OPEN)
    rows = list((await session.execute(query.with_for_update())).scalars())
    for row in rows:
        await close(session, row, DecisionState.DISMISSED, None)
        if over:
            await session.execute(update(Decision).where(Decision.id == row.id).values(material=""))
    return len(rows)


async def settle(session: AsyncSession, item_ids: Collection[UUID], *, over: bool = False) -> None:
    """In a command that settles these tasks elsewhere: their cards close with it, and its undo opens them again."""
    await close_open(session, [f"{TASK}{each}" for each in item_ids], over=over)


async def asked_about(session: AsyncSession) -> frozenset[UUID]:
    """The tasks whose question about what is in the way waits for you: none gets a time by itself until then."""
    query = select(Decision.item_id).where(
        Decision.matter_key.startswith(IN_THE_WAY, autoescape=True), Decision.state == DecisionState.OPEN
    )
    return frozenset(each for each in (await session.execute(query)).scalars() if each is not None)
