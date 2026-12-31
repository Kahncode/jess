"""Whether work is worth looking back on (D164), read from what its runs did. No model is asked."""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import ColumnElement, exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.db.models import ChangeSet
from jess.db.run_models import ToolCall
from jess.db.time_models import Run

MANY = 10
CORRECTED = "skills_corrected"


async def has_something(session: AsyncSession, runs: Sequence[UUID]) -> bool:
    """You corrected it or undid it, something failed and then worked, or it took many steps."""
    of_these = ToolCall.run_id.in_(runs)
    if (await session.execute(select(func.count()).select_from(ToolCall).where(of_these))).scalar_one() >= MANY:
        return True
    return bool((await session.execute(select(or_(_corrected(runs), _undone(runs), _worked_later(runs))))).scalar_one())


def _corrected(runs: Sequence[UUID]) -> ColumnElement[bool]:
    return exists().where(ToolCall.run_id.in_(runs), ToolCall.tool == CORRECTED, ToolCall.status == "done")


def _undone(runs: Sequence[UUID]) -> ColumnElement[bool]:
    return exists().where(Run.id.in_(runs), ChangeSet.undoes == Run.change_set_id, ChangeSet.actor == "you")


def _worked_later(runs: Sequence[UUID]) -> ColumnElement[bool]:
    """The same tool, in the same run: the way that worked is what may be worth keeping."""
    failed, then = aliased(ToolCall), aliased(ToolCall)
    return exists().where(
        failed.run_id.in_(runs),
        failed.status.in_(("failed", "refused")),
        then.run_id == failed.run_id,
        then.tool == failed.tool,
        then.status == "done",
        then.id > failed.id,
    )
