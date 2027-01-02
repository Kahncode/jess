"""What a task's page, and the cards of its work, say of Jess's work on it: where it is, and what it made."""

from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import ColumnElement, Select, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.task_work import WorkBeside, WorkStep, WorkTask, WorkTook
from jess.commands.item_work.holding import HeldBy, held_by
from jess.commands.items.common import Owner
from jess.commands.items.log import EntryKind
from jess.commands.layer import Actor
from jess.commands.runs.leases import RunKind
from jess.db.item_work_models import ItemWork
from jess.db.models import Item, ItemEvent, Space
from jess.db.run_models import ToolCall
from jess.db.time_models import Run


class JessAtWork(BaseModel):
    state: Literal["working", "waiting", "held"]
    # While `held`: by what. None: it starts within a minute
    held_by: HeldBy | None
    # What it is at, in a line
    doing: str | None
    since: datetime


class JessMade(BaseModel):
    """What its last work on the task came to, or has so far."""

    # Markdown
    text: str
    at: datetime


async def jess_at_work(session: AsyncSession, item_id: UUID) -> JessAtWork | None:
    work = await session.scalar(select(ItemWork).where(ItemWork.item_id == item_id, ItemWork.state != "ended"))
    if work is None:
        return None
    by = await held_by(session, work) if work.state == "held" else None
    return JessAtWork.model_validate(
        {"state": work.state, "held_by": by, "doing": work.doing, "since": work.created_at}
    )


def _runs_on(item_id: UUID, since: datetime | None = None) -> Select[UUID]:
    """Those of its work, as no other run of an agent is about a task."""
    runs = select(Run.id).where(Run.item_id == item_id, Run.kind == RunKind.AGENT)
    return runs if since is None else runs.where(Run.started_at >= since)


async def jess_made(session: AsyncSession, item_id: UUID, since: datetime | None = None) -> JessMade | None:
    """`since`: of the work that began then alone."""
    query = select(ItemEvent.text, ItemEvent.created_at).where(
        ItemEvent.item_id == item_id,
        ItemEvent.kind == EntryKind.NOTE,
        ItemEvent.actor == Actor.JESS,
        ItemEvent.run_id.in_(_runs_on(item_id, since)),
    )
    last = (await session.execute(query.order_by(ItemEvent.id.desc()).limit(1))).first()
    return None if last is None else JessMade(text=last.text or "", at=last.created_at)


async def _took(session: AsyncSession, work: ItemWork) -> WorkTook:
    its = _runs_on(work.item_id, work.created_at)
    lasted = func.extract("epoch", Run.finished_at - Run.started_at).label("seconds")
    all_of_them: ColumnElement[bool] = or_(Run.id.in_(its), Run.parent_run_id.in_(its))
    runs = (await session.execute(select(Run.id, Run.parent_run_id, Run.cost, lasted).where(all_of_them))).all()
    calls = select(ToolCall).where(ToolCall.run_id.in_([each.id for each in runs])).order_by(ToolCall.id)
    return WorkTook(
        tools=[
            WorkStep.model_validate({"tool": each.tool, "status": each.status, "said": each.result or each.refusal})
            for each in (await session.scalars(calls)).all()
        ],
        # Those it started ran within it
        seconds=sum(float(each.seconds or 0) for each in runs if each.parent_run_id is None),
        cost=sum((each.cost for each in runs), start=Decimal(0)),
    )


async def task_of(session: AsyncSession, item_id: UUID) -> WorkTask:
    query = select(Item.title, Item.owner, Item.due, Space.name).join(Space, Space.id == Item.space_id)
    title, owner, due, space = (await session.execute(query.where(Item.id == item_id))).one()
    return WorkTask(item_id=item_id, title=title, owner=Owner(owner), due=due, space=space)


async def work_beside(
    session: AsyncSession, item_id: UUID, state: Literal["ready", "asks", "stuck"]
) -> WorkBeside | None:
    """Of its last work, which its cards are about. None: the task is gone."""
    work = await session.scalar(
        select(ItemWork).where(ItemWork.item_id == item_id).order_by(ItemWork.id.desc()).limit(1)
    )
    if work is None:
        return None
    made = await jess_made(session, item_id, work.created_at)
    return WorkBeside(
        task=await task_of(session, item_id),
        state=state,
        found=None if made is None else made.text,
        took=await _took(session, work),
    )
