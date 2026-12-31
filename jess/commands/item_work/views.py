"""What a task's page says of Jess's work on it: at work, waiting for you, or what holds it."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.item_work.holding import HeldBy, held_by
from jess.db.item_work_models import ItemWork


class JessAtWork(BaseModel):
    state: Literal["working", "waiting", "held"]
    # While `held`: by what. None: it starts within a minute
    held_by: HeldBy | None
    # What it is at, in a line
    doing: str | None
    since: datetime


async def jess_at_work(session: AsyncSession, item_id: UUID) -> JessAtWork | None:
    work = await session.scalar(select(ItemWork).where(ItemWork.item_id == item_id, ItemWork.state != "ended"))
    if work is None:
        return None
    by = await held_by(session, work) if work.state == "held" else None
    return JessAtWork.model_validate(
        {"state": work.state, "held_by": by, "doing": work.doing, "since": work.created_at}
    )
