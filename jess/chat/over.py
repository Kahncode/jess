"""The limit a reply is over (D99), as its message keeps it."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.costs.ledger import Purpose, limit_reached
from jess.commands.models.roles import Role
from jess.commands.runs.leases import HeldRun


async def over_limit(session: AsyncSession, held: HeldRun) -> dict[str, Any] | None:
    purpose = Purpose(Role.CHAT, item_id=held.item_id, run_id=held.id)
    if (reached := await limit_reached(session, purpose)) is None:
        return None
    limit, used = reached
    return {"target": limit.target.model_dump(mode="json"), "amount": str(limit.amount), "used": str(used)}
