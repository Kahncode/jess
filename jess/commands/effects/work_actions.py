"""The kinds of work Jess learned to take (tech §2.6), as the trust rules list them: one action for each, in its space."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.effects.actions import Effect, OwnAction, allowable
from jess.commands.effects.limits import Limit
from jess.commands.effects.tool_actions import tool_action_of
from jess.db.work_offer_models import WorkKind


def work_action(kind_id: UUID) -> str:
    """No effect has this name, so a rule for it lets nothing out."""
    return f"work.{kind_id.hex}"


async def kinds_as_actions(session: AsyncSession) -> dict[str, OwnAction]:
    """Those you have seen, the oldest first: one named beside someone else's words is listed after your yes to it."""
    query = select(WorkKind).where(~WorkKind.outside).order_by(WorkKind.id)
    return {
        work_action(each.id): OwnAction(does=each.name, limit=Limit.WORK, space_id=each.space_id)
        for each in (await session.scalars(query)).all()
    }


async def saved_action_of(session: AsyncSession, connection: str, action: str) -> type[Effect] | OwnAction | None:
    """What a rule there is about. None: it is gone."""
    known = allowable().get(action) or await tool_action_of(session, connection, action)
    return known or (await kinds_as_actions(session)).get(action)
