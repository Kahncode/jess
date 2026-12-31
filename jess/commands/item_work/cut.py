"""What a run on a task left when it was cut short, and whether it may have acted outside Jess (tech §1.8)."""

from uuid import UUID

from sqlalchemy import CTE, exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.layer import Actor, CommandError
from jess.commands.undo import undo
from jess.db.effect_models import EffectRow
from jess.db.models import ChangeSet
from jess.db.run_models import RunReached, ToolCall
from jess.db.time_models import Run

# What may go out of the sandbox, or to a service, without an effect of its own
_GOES_OUT = ("code_git", "code_run", "scripts_run", "web_download")


def _with_those_under(run_id: UUID) -> CTE:
    tree = select(Run.id).where(Run.id == run_id).cte("tree", recursive=True)
    child = aliased(Run)
    return tree.union_all(select(child.id).join(tree, child.parent_run_id == tree.c.id))


async def may_have_acted(session: AsyncSession, run_id: UUID) -> bool:
    """Whether the run, or one it started, did anything outside Jess that trying again could do twice."""
    runs = select(_with_those_under(run_id).c.id)
    made = exists().where(EffectRow.run_id.in_(runs), EffectRow.state.in_(("waiting", "running", "done", "uncertain")))
    reached = exists().where(
        RunReached.run_id.in_(runs), RunReached.result != "refused", RunReached.method.not_in(("GET", "HEAD"))
    )
    # Cut in the middle: the proxy may not have said yet what it reached
    going = exists().where(ToolCall.run_id.in_(runs), ToolCall.tool.in_(_GOES_OUT), ToolCall.status == "running")
    return bool(await session.scalar(select(or_(made, reached, going))))


async def take_back(session: AsyncSession, run: Run) -> bool:
    """Undo what it had written by then. False: something it wrote was changed since, so it can't be."""
    undone = aliased(ChangeSet)
    query = select(ChangeSet.id).where(ChangeSet.id == run.change_set_id)
    query = query.where(~exists().where(undone.undoes == ChangeSet.id))
    if (wrote := await session.scalar(query)) is None:
        return True
    try:
        async with session.begin_nested():
            await undo(session, wrote, actor=Actor.JESS)
    except CommandError:
        return False
    return True
