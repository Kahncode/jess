"""Your notifications as the app and Activity read them: what each was, and why it came, waited or didn't come."""

from collections.abc import Collection
from datetime import datetime
from typing import Self
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.notification_models import (
    LessOfThis,
    NotificationKind,
    NotificationReason,
    NotificationRow,
    NotificationState,
)


class NotificationView(BaseModel):
    id: UUID
    kind: NotificationKind
    state: NotificationState
    reason: NotificationReason
    # The reason in words: "You asked me to tell you."
    why: str
    title: str
    # The page of the app it opens
    opens: str
    decision_id: UUID | None
    # "Less of this" is offered on it: you didn't say it yet
    can_less: bool
    # The signed-in devices it was pushed to, and those that showed it in the app
    devices: list[UUID]
    shown_on: list[UUID]
    created_at: datetime
    sent_at: datetime | None

    @classmethod
    def of(cls, row: NotificationRow, less: Collection[str]) -> Self:
        given = {name: getattr(row, name) for name in cls.model_fields if name != "can_less"}
        return cls.model_validate(given | {"can_less": row.sort is not None and row.sort not in less})


async def _less(session: AsyncSession) -> set[str]:
    return set((await session.execute(select(LessOfThis.sort))).scalars())


async def list_notifications(
    session: AsyncSession, *, before: UUID | None, decision_id: UUID | None, limit: int
) -> list[NotificationView]:
    """The newest first, from the one before `before`: sent, held, refused and settled. `decision_id`: of that card."""
    query = select(NotificationRow).order_by(NotificationRow.id.desc()).limit(limit)
    if before is not None:
        query = query.where(NotificationRow.id < before)
    if decision_id is not None:
        query = query.where(NotificationRow.decision_id == decision_id)
    rows = (await session.execute(query.execution_options(populate_existing=True))).scalars().all()
    less = await _less(session)
    return [NotificationView.of(row, less) for row in rows]


async def notified_in(session: AsyncSession, entries: Collection[UUID]) -> dict[UUID, list[NotificationView]]:
    """By their entry in Activity: those that went out as one are together."""
    query = select(NotificationRow).where(NotificationRow.change_set_id.in_(entries)).order_by(NotificationRow.id)
    found: dict[UUID, list[NotificationView]] = {}
    less = await _less(session)
    for row in (await session.execute(query.execution_options(populate_existing=True))).scalars():
        if row.change_set_id is not None:
            found.setdefault(row.change_set_id, []).append(NotificationView.of(row, less))
    return found
