"""Jobs queued again every minute or two, one for each account: what the queue holds of them."""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

# A thousand a day for each account: an ended one is of no use, and what it found is with the account
_FORGET = text(
    "DELETE FROM procrastinate_jobs"
    " WHERE task_name = :task AND status IN ('succeeded', 'failed', 'cancelled', 'aborted')"
)
_QUEUED = text("SELECT args->>:argument FROM procrastinate_jobs WHERE task_name = :task AND status = 'todo'")


async def forget_ended(session: AsyncSession, task: str) -> None:
    await session.execute(_FORGET, {"task": task})


async def queued_values(session: AsyncSession, task: str, argument: str) -> set[str]:
    """The value of this argument in each job that still waits."""
    return set((await session.execute(_QUEUED, {"task": task, "argument": argument})).scalars())
