"""
The check of a condition that watches (tech §3.3): it only starts the look, a run of its own, which fires it.

One look at a time, and none once its item ended or Jess is paused on it. At its deadline, the deadline fires it.
"""

from datetime import datetime, timedelta

from sqlalchemy import exists, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.conditions.registry import Check, Checked, register_check
from jess.commands.conditions.watch_state import WATCH
from jess.commands.items.common import OPEN_STATUSES
from jess.commands.runs.agents import queue_run
from jess.commands.runs.leases import NewRun, RunKind
from jess.db.models import Item
from jess.db.reminder_models import Condition, ConditionState, Reminder
from jess.db.time_models import Run


async def start_look(session: AsyncSession, condition: Condition, saved: str | None, now: datetime) -> Checked:
    from jess.commands.watching.looking import look  # noqa: PLC0415 - it fires conditions, which run checks

    nothing = Checked(fire=False, state=saved)
    if condition.deadline is not None and condition.deadline <= now:
        return nothing
    query = (
        select(Item.id)
        .join(Reminder, Reminder.item_id == Item.id)
        .where(Reminder.condition_id == condition.id, Item.status.in_(OPEN_STATUSES), Item.jess_paused.is_(False))
    )
    item_id = (await session.execute(query)).scalar_one_or_none()
    last = select(ConditionState.run_id).where(ConditionState.condition_id == condition.id).scalar_subquery()
    going = exists().where(Run.id == last, Run.status == "running")
    if item_id is None or (await session.execute(select(going))).scalar_one():
        return nothing
    run_id = await queue_run(session, look, NewRun(RunKind.MODEL, "background", item_id=item_id, tainted=True))
    await session.execute(
        update(ConditionState).where(ConditionState.condition_id == condition.id).values(run_id=run_id)
    )
    return nothing


register_check(Check(name=WATCH, interval=timedelta(hours=1), run=start_look))
