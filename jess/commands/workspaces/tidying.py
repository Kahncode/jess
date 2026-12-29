"""
Every night, the workspaces of closed tasks go, and those no run used for 14 days (tech §1.7). So do such packages.

What is worth keeping was kept with the task (`files_keep`). The worker turns the routine on by itself
(`jess.worker.first_backup`).
"""

import asyncio
from datetime import UTC, datetime, time, timedelta

from sqlalchemy import and_, delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.runs.registry import Need, Outcome, Routine, RunResult, register_routine
from jess.commands.workspaces.folder import Folder, left_behind
from jess.commands.workspaces.kept import CLOSED
from jess.commands.workspaces.packages import drop_unused
from jess.db.models import Item
from jess.db.workspace_models import Workspace
from jess.settings import get_settings

AT = time(4, tzinfo=UTC)
IDLE = timedelta(days=14)
# A program works for half an hour at most, and one of a task closed meanwhile brings its files back
_STILL_AT_WORK = timedelta(hours=1)


def _next_night(after: datetime) -> datetime:
    tonight = datetime.combine(after.astimezone(UTC).date(), AT)
    return tonight if tonight > after else tonight + timedelta(days=1)


async def tidy(session: AsyncSession, now: datetime) -> int:
    closed = select(Item.id).where(Item.status.in_(CLOSED))
    over = or_(
        Workspace.used_at < now - IDLE,
        and_(Workspace.item_id.in_(closed), Workspace.used_at < now - _STILL_AT_WORK),
    )
    gone = list((await session.execute(delete(Workspace).where(over).returning(Workspace.id))).scalars())
    known = set((await session.execute(select(Workspace.id))).scalars())

    def remove() -> int:
        # A folder kept by a failure here has no workspace, and goes the next night
        folders = {*gone, *left_behind(known)}
        for each in folders:
            Folder(each).delete()
        drop_unused()
        return len(folders)

    return await asyncio.to_thread(remove)


async def _script(session: AsyncSession) -> Outcome:
    removed = await tidy(session, datetime.now(UTC))
    return Outcome(result=RunResult.SILENT, output=f"Removed the working files of {removed} tasks")


async def _has_folder(session: AsyncSession) -> bool:  # noqa: ARG001
    return get_settings().workspaces.root is not None


ROUTINE = register_routine(
    Routine(
        name="workspaces.tidy",
        label="the clearing of working files",
        script=_script,
        next_time=_next_night,
        needs=(Need(what="the folder of working files", present=_has_folder),),
    )
)
