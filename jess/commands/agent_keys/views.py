"""A key as Settings shows it, never with its secret, and what its agent did lately."""

from datetime import date, datetime
from typing import Any, Self
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import OPEN_STATUSES
from jess.commands.layer import NotFoundError
from jess.commands.series import clock
from jess.db.agent_models import AgentKeyRow, AgentToken
from jess.db.models import Change, ChangeSet, Item

_LATELY = 10


class AgentKeyNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such key")


class AgentKeyView(BaseModel):
    id: UUID
    name: str
    can_read: bool
    can_add: bool
    can_update: bool
    trusted: bool
    space_ids: list[UUID]
    # The last day it works; None: it doesn't end
    ends_on: date | None
    ended: bool
    # To the minute; None: never yet, with the key it has now
    last_used_at: datetime | None
    created_at: datetime

    @classmethod
    def of(cls, row: AgentKeyRow, last_used_at: datetime | None) -> Self:
        names = cls.model_fields.keys() - {"ended", "last_used_at"}
        values: dict[str, Any] = {name: getattr(row, name) for name in names}
        ended = row.ends_at is not None and row.ends_at <= clock.now()
        return cls(**values, ended=ended, last_used_at=last_used_at)


class AgentDid(BaseModel):
    # Its entry in Activity
    id: UUID
    created_at: datetime
    summary: str
    # It added something that waits for your yes
    waiting: bool


class AgentKeyPage(AgentKeyView):
    # The newest first
    lately: list[AgentDid]


async def get_key(session: AsyncSession, key_id: UUID, *, lock: bool = False) -> AgentKeyRow:
    query = select(AgentKeyRow).where(AgentKeyRow.id == key_id, AgentKeyRow.removed_at.is_(None))
    query = query.execution_options(populate_existing=True)
    row = (await session.execute(query.with_for_update() if lock else query)).scalar_one_or_none()
    if row is None:
        raise AgentKeyNotFoundError
    return row


async def _last_used(session: AsyncSession) -> dict[UUID, datetime | None]:
    return dict((await session.execute(select(AgentToken.key_id, AgentToken.last_used_at))).all())


async def list_keys(session: AsyncSession) -> list[AgentKeyView]:
    """The oldest first."""
    used = await _last_used(session)
    query = select(AgentKeyRow).where(AgentKeyRow.removed_at.is_(None)).order_by(AgentKeyRow.id)
    return [AgentKeyView.of(row, used.get(row.id)) for row in await session.scalars(query)]


async def view_key(session: AsyncSession, key_id: UUID) -> AgentKeyView:
    return AgentKeyView.of(await get_key(session, key_id), (await _last_used(session)).get(key_id))


async def read_key(session: AsyncSession, key_id: UUID) -> AgentKeyPage:
    view = await view_key(session, key_id)
    waiting = exists().where(
        Change.change_set_id == ChangeSet.id,
        Change.table_name == "items",
        Change.before.is_(None),
        Item.id == Change.row_id,
        Item.state == "candidate",
        Item.status.in_(OPEN_STATUSES),
    )
    query = select(ChangeSet.id, ChangeSet.created_at, ChangeSet.summary, waiting.label("waiting"))
    query = query.where(ChangeSet.agent_key_id == key_id).order_by(ChangeSet.id.desc()).limit(_LATELY)
    lately = [AgentDid(**row) for row in (await session.execute(query)).mappings()]
    return AgentKeyPage(**view.model_dump(), lately=lately)


async def names_of(session: AsyncSession, key_ids: set[UUID]) -> dict[UUID, str]:
    """Those of removed keys too, for Activity."""
    if not key_ids:
        return {}
    query = select(AgentKeyRow.id, AgentKeyRow.name).where(AgentKeyRow.id.in_(key_ids))
    return dict((await session.execute(query)).all())
