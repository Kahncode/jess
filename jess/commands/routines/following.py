"""
The next wake of each routine, kept at its next time (tech §3.13) once your windows, time zone, time off or it changed.

Run at the end of every change set that wrote one of them, an undo's too. A time you moved by hand stays, and a wake
that is due already runs. One that starts on an event has a wake only then (`watching`). A routine that ran today, or this week, waits for the next one.
One with every part off has none, not even the time you moved it to: that one is back with its first part on again. So
is the goals review while you have no goal for the year.
"""

import uuid
from datetime import datetime

from sqlalchemy import delete, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.followers import follow_tables
from jess.commands.routines.hours import next_run, your_hours
from jess.commands.routines.rows import list_routines
from jess.commands.routines.schedule import WhenHappens, YourHours
from jess.commands.routines.spec import RoutineView
from jess.commands.runs.holds import Holds, holds_of
from jess.commands.series import clock
from jess.db.time_models import Routine, Run, Wake
from jess.db.user import require_user


async def follow_hours(session: AsyncSession) -> None:
    routines = {each.runs_as: each for each in await list_routines(session) if each.is_on}
    if not routines:
        return
    hours, now = await your_hours(session), clock.now()
    query = select(Routine).where(Routine.name.in_(routines)).execution_options(populate_existing=True)
    for row in (await session.execute(query)).scalars().all():
        if routines[row.name].rests:
            # A run that is under way ends its own wake
            await session.execute(delete(Wake).where(Wake.routine_id == row.id, Wake.run_id.is_(None)))
        else:
            await _follow(session, row, hours, routines[row.name], now)


async def _follow(session: AsyncSession, row: Routine, hours: YourHours, routine: RoutineView, now: datetime) -> None:
    query = select(Wake).where(Wake.routine_id == row.id).with_for_update()
    wake = (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()
    holds = await holds_of(session, row.id)
    if wake is not None and (wake.run_id is not None or wake.due_at <= now or wake.due_at == holds.moved_to):
        return
    after = max(now, holds.moved_from) if holds.moved_from else now
    due_at = next_run(hours, routine, after)
    if wake is not None and due_at == wake.due_at:
        return
    ran = select(Run.started_at, Run.result).where(Run.routine == row.name, Run.trigger == "wake")
    last = ran.where(Run.status != "missed").order_by(Run.started_at.desc()).limit(1)
    if (run := (await session.execute(last)).first()) is not None:
        on_an_event = isinstance(routine.schedule, WhenHappens)
        if run.result == "failed" and wake is not None and (on_an_event or (due_at and wake.due_at < due_at)):
            return  # it is tried again before its next time
        due_at = next_run(hours, routine, max(after, hours.once_per(routine.schedule, run.started_at)))
    if wake is None:
        if _still_to_come(holds, now, run.started_at if run else None):
            due_at = holds.moved_to
        if due_at is not None:
            ids = {"id": uuid.uuid7(), "user_id": await require_user(session)}
            await session.execute(insert(Wake).values(**ids, kind="routine", routine_id=row.id, due_at=due_at))
        return
    if due_at is None:
        await session.execute(delete(Wake).where(Wake.id == wake.id))
        return
    await session.execute(update(Wake).where(Wake.id == wake.id).values(due_at=due_at))
    if holds.skipped_at == wake.due_at:
        # The one you skipped is still the next one
        await session.execute(update(Routine).where(Routine.id == row.id).values(skipped_at=due_at))


def _still_to_come(holds: Holds, now: datetime, ran_at: datetime | None) -> bool:
    """Whether the time you moved is still ahead: a run since the time it was moved from stood for it."""
    if holds.moved_from is None or holds.moved_to is None or holds.moved_to <= now:
        return False
    return ran_at is None or ran_at < holds.moved_from


follow_tables(
    {"windows", "time_ranges", "settings", "trips", "made_routines", "routine_parts", "time_off"}, follow_hours
)
