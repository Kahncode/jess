"""The wake of a routine whose times follow your settings, kept at its next time once they changed."""

import uuid

from sqlalchemy import delete, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.runs.holds import holds_of
from jess.commands.runs.registry import NextTime
from jess.commands.series import clock
from jess.db.time_models import Routine, Wake
from jess.db.user import require_user


async def keep_next_time(session: AsyncSession, name: str, next_time: NextTime) -> None:
    """Nothing for a routine that is off. A wake you moved or skipped stays, and one that is due or runs."""
    row = (await session.execute(select(Routine.id).where(Routine.name == name))).scalar_one_or_none()
    if row is None:
        return
    query = select(Wake).where(Wake.routine_id == row).with_for_update()
    wake = (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()
    now, holds = clock.now(), await holds_of(session, row)
    if wake is not None and (
        wake.run_id is not None or wake.due_at <= now or wake.due_at in (holds.moved_to, holds.skipped_at)
    ):
        return
    due_at = next_time(now)
    if wake is not None:
        this = Wake.id == wake.id
        await session.execute(update(Wake).where(this).values(due_at=due_at) if due_at else delete(Wake).where(this))
    elif due_at is not None:
        ids = {"id": uuid.uuid7(), "user_id": await require_user(session)}
        await session.execute(insert(Wake).values(**ids, kind="routine", routine_id=row, due_at=due_at))
