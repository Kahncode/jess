"""What the runs behind a chat's replies left for you to see: their cost, and the pages of the web they used."""

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.chat.runs_of import runs_behind
from jess.db.time_models import Run
from jess.outside.markers import unmarked


class PageFrom(BaseModel):
    """A page of the web a reply is from, linked under it."""

    address: str
    # Its own words, someone else's. Empty: it has none
    title: str
    read_at: datetime


@dataclass
class Started:
    cost: Decimal = Decimal(0)
    pages: list[PageFrom] = field(default_factory=list)


async def read_started(session: AsyncSession, chat_id: UUID) -> dict[UUID, Started]:
    """By the turn that started them, or the work they are of."""
    behind = runs_behind(chat_id)
    query = (
        select(behind.c.said_by, Run.cost, Run.state["result"]["pages"], Run.finished_at)
        .join(Run, Run.id == behind.c.id)
        .where(Run.id != behind.c.said_by)
        .order_by(Run.id)
    )
    started: dict[UUID, Started] = {}
    for turn_id, cost, pages, at in (await session.execute(query)).all():
        theirs = started.setdefault(turn_id, Started())
        theirs.cost += cost
        known = {each.address for each in theirs.pages}
        theirs.pages += [
            PageFrom(address=each["address"], title=unmarked(each["title"]), read_at=at)
            for each in pages or []
            if at is not None and each["address"] not in known
        ]
    return started
