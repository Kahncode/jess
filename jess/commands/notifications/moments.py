"""What decides now, read from your settings, your windows, your time off, "Less of this", your check-ins and what went out today."""

from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.notifications.gate import Moment, counts
from jess.commands.notifications.quiet import quiet_until
from jess.commands.routines.hours import your_hours
from jess.commands.runs.holds import routine_holds
from jess.commands.runs.registry import RunResult, every_routine
from jess.commands.series.rules import comes_at
from jess.commands.settings import SettingsView, read_settings
from jess.commands.time_off.away import read_away
from jess.db.notification_models import LessOfThis, NotificationKind, NotificationRow
from jess.db.time_models import Routine as RoutineRow
from jess.db.time_models import Run, Wake

_COUNTED = [kind.value for kind in NotificationKind if counts(kind)]


async def read_moment(session: AsyncSession, now: datetime) -> Moment:
    settings, hours = await read_settings(session), await your_hours(session)
    midnight = comes_at(now.astimezone(hours.zone).date(), None, hours.zone)
    next_one, last_one = await _check_ins(session, now)
    return Moment(
        now=now,
        off=_off(settings),
        less=frozenset((await session.execute(select(LessOfThis.sort))).scalars()),
        quiet_until=quiet_until(hours, now),
        left=None if settings.notify_limit is None else settings.notify_limit - await _sent_since(session, midnight),
        next_check_in=next_one,
        last_check_in=last_one,
        away=await read_away(session, now),
    )


def _off(settings: SettingsView) -> frozenset[NotificationKind]:
    on = {
        NotificationKind.DECISION: settings.notify_decisions,
        NotificationKind.FAILURE: settings.notify_failures,
        NotificationKind.ASKED: settings.notify_asked,
        NotificationKind.CHECK_IN: settings.notify_check_ins,
        NotificationKind.TOGETHER: settings.notify_together,
    }
    return frozenset(kind for kind, is_on in on.items() if not is_on)


async def _sent_since(session: AsyncSession, since: datetime) -> int:
    """What went out as one counts once, unless all of it is of your own time."""
    query = select(func.count(func.distinct(NotificationRow.change_set_id)))
    counted = query.where(NotificationRow.sent_at >= since, NotificationRow.kind.in_(_COUNTED))
    return (await session.execute(counted)).scalar_one()


async def _check_ins(session: AsyncSession, now: datetime) -> tuple[datetime | None, datetime | None]:
    """The next check-in, or now when one is due or running; and when the last one that told you something began."""
    routines = {name: each for name, each in (await every_routine(session)).items() if each.check_in is not None}
    if not routines:
        return None, None
    holds = await routine_holds(session)
    query = select(RoutineRow.id, RoutineRow.name, Wake.due_at, Wake.run_id).join(
        Wake, Wake.routine_id == RoutineRow.id
    )
    coming: list[datetime] = []
    for routine_id, name, due_at, run_id in await session.execute(query.where(RoutineRow.name.in_(routines))):
        at = now if run_id is not None else holds[routine_id].next_shown(routines[name], due_at)
        if at is not None:
            coming.append(at)
    told = select(func.max(Run.started_at)).where(
        Run.routine.in_(routines),
        Run.trigger == "wake",
        Run.result == RunResult.DELIVER.value,
        Run.started_at > now - timedelta(days=40),
    )
    return min(coming, default=None), (await session.execute(told)).scalar_one()
