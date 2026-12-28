"""How much disk workspaces may take (tech §1.7): the usual, or what you allowed on a card."""

import uuid
from typing import Self
from uuid import UUID

from pydantic import Field
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Command, Done
from jess.db.user import require_user
from jess.db.workspace_models import Workspace, WorkspaceRoom
from jess.settings import get_settings

MEGABYTE = 1024 * 1024


class MoreRoom(Command[None]):
    """For one workspace, or for all of them together (`workspace_id` None)."""

    command = "workspaces.more_room"
    only_yours = True
    workspace_id: UUID | None = None
    mb: int = Field(ge=1, le=1024 * 1024)

    async def apply(self, session: AsyncSession) -> Done[None]:
        values = {"id": uuid.uuid7(), "user_id": await require_user(session), "workspace_id": self.workspace_id}
        added = insert(WorkspaceRoom).values(**values, mb=self.mb)
        await session.execute(
            added.on_conflict_do_update(index_elements=["user_id", "workspace_id"], set_={"mb": added.excluded.mb})
        )
        whose = "all tasks" if self.workspace_id is None else "a task"
        return Done(f"Gave the working files of {whose} {self.mb} MB", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:  # noqa: ARG003
        return cls(mb=4096)


async def room_mb(session: AsyncSession, workspace_id: UUID | None) -> int:
    query = select(WorkspaceRoom.mb).where(WorkspaceRoom.workspace_id.is_not_distinct_from(workspace_id))
    allowed, usual = (await session.execute(query)).scalar_one_or_none(), get_settings().workspaces
    if workspace_id is None:
        return max(allowed or 0, usual.max_total_mb)
    return min(max(allowed or 0, usual.max_mb), most_mb())


def most_mb() -> int:
    """Of one, whatever you allow: a run holds it in memory."""
    return 2 * get_settings().workspaces.max_mb


async def all_are_full(session: AsyncSession) -> bool:
    used = (await session.execute(select(func.coalesce(func.sum(Workspace.size_bytes), 0)))).scalar_one()
    return int(used) >= await room_mb(session, None) * MEGABYTE
