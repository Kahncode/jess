"""
When what slipped is looked at (features §12): at the end of the day's plan, and before the next morning.

The first is when work ends, as the evening wrap: what slipped then has its new time to show. The second finds what was
planned later that evening, or on a day that had no end, before the morning brief. Both follow your windows, so the
routine's wake moves with them.
"""

import uuid
from collections.abc import Mapping
from datetime import datetime, timedelta

from sqlalchemy import delete, insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.backups.first import try_first
from jess.commands.followers import follow_tables
from jess.commands.planning.arriving import JOB, is_planning
from jess.commands.routines.hours import your_hours
from jess.commands.routines.schedule import Follows, FollowsHours, YourHours
from jess.commands.runs.holds import holds_of
from jess.commands.runs.registry import Kept, Outcome, Routine, RunResult, register_kept
from jess.commands.series import clock
from jess.db.time_models import Routine as RoutineRow
from jess.db.time_models import Wake
from jess.db.user import require_user
from jess.jobs import defer

NAME = "plan.slipped"
LABEL = "new times for what wasn't done"
# Before the first window of the day, and so before the brief
BEFORE_THE_DAY = timedelta(minutes=30)


def next_end(hours: YourHours, after: datetime) -> datetime | None:
    """None: no window in more than a year."""
    evening = hours.next_time(FollowsHours(follows=Follows.WORK_END), after)
    morning = hours.next_time(FollowsHours(follows=Follows.FIRST_WINDOW), after + BEFORE_THE_DAY)
    return min((each for each in (evening, morning and morning - BEFORE_THE_DAY) if each), default=None)


async def _script(session: AsyncSession) -> Outcome:
    from jess.commands.planning.keeping import keep_up  # noqa: PLC0415 - as the daily check

    await defer(session, keep_up, slipped=True)
    return Outcome(result=RunResult.SILENT, output="Looking for what wasn't done in its time")


async def _routine(session: AsyncSession) -> Routine:
    hours = await your_hours(session)
    return Routine(name=NAME, label=LABEL, script=_script, next_time=lambda after: next_end(hours, after))


async def _read(session: AsyncSession) -> Mapping[str, Routine]:
    return {NAME: await _routine(session)}


register_kept(Kept(prefix=NAME, read=_read, gone=LABEL))


# Its run is due or under way, or what it queued is: a wake whose run works moves on with it
_LOOKING = text("""
    SELECT EXISTS (
        SELECT FROM wakes w JOIN routines r ON r.id = w.routine_id WHERE r.name = :routine AND w.due_at <= :now
    ) OR EXISTS (
        SELECT FROM procrastinate_jobs
        WHERE task_name = :job AND status IN ('todo', 'doing') AND (args ->> 'slipped')::boolean
            AND coalesce(scheduled_at <= :now, true)
    )
""")


async def is_looking(session: AsyncSession, now: datetime) -> bool:
    """Whether what slipped may still get its new times: the brief and the wrap, which show them, wait for it."""
    return (await session.execute(_LOOKING, {"routine": NAME, "now": now, "job": JOB})).scalar_one()


async def turn_on(session: AsyncSession, now: datetime) -> None:
    """From your first replan on, as the daily check. Turned off afterwards, it stays off."""
    if await is_planning(session):
        await try_first(session, await _routine(session), now)


async def follow_hours(session: AsyncSession) -> None:
    """Its wake moves with your windows, but for one you moved or skipped, and one that is due or runs."""
    row = (await session.execute(select(RoutineRow.id).where(RoutineRow.name == NAME))).scalar_one_or_none()
    if row is None:
        return
    query = select(Wake).where(Wake.routine_id == row).with_for_update()
    wake = (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()
    now, holds = clock.now(), await holds_of(session, row)
    if wake is not None and (
        wake.run_id is not None or wake.due_at <= now or wake.due_at in (holds.moved_to, holds.skipped_at)
    ):
        return
    due_at = next_end(await your_hours(session), now)
    if wake is not None:
        this = Wake.id == wake.id
        await session.execute(update(Wake).where(this).values(due_at=due_at) if due_at else delete(Wake).where(this))
    elif due_at is not None:
        ids = {"id": uuid.uuid7(), "user_id": await require_user(session)}
        await session.execute(insert(Wake).values(**ids, kind="routine", routine_id=row, due_at=due_at))


follow_tables({"windows", "time_ranges", "settings"}, follow_hours)
