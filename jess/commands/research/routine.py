"""
"Research before your tasks" (features §11, tech §5.4): at 01:00 at home, one run for each task of the day to look at.

A day with none is skipped, and no model is called.
"""

from collections.abc import Mapping
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.backups.first import try_first
from jess.commands.calendars.days import zone_or_utc
from jess.commands.models.key import NEEDS_KEY
from jess.commands.research.choosing import NAME, claim, let_go_of_cut, to_look_up
from jess.commands.routines.kinds import PartRow
from jess.commands.runs.cards import home_zone
from jess.commands.runs.leases import NewRun, RunKind
from jess.commands.runs.registry import Kept, Outcome, Routine, RunResult, Source, register_kept
from jess.commands.runs.routines import is_on
from jess.commands.series import clock

LABEL = "the research before your tasks"
_AT = time(1)


def next_night(after: datetime, zone: ZoneInfo) -> datetime:
    today = after.astimezone(zone).date()
    first = datetime.combine(today, _AT, zone)
    return first if first > after else datetime.combine(today + timedelta(days=1), _AT, zone)


async def _today(session: AsyncSession) -> tuple[date, ZoneInfo]:
    zone = await zone_or_utc(session)
    return clock.now().astimezone(zone).date(), zone


async def _marker(session: AsyncSession) -> str | None:
    """Unchanged while there is nothing to look at: the run is then skipped."""
    await let_go_of_cut(session)
    return None if (await to_look_up(session, *await _today(session))).now else "nothing"


async def _script(session: AsyncSession) -> Outcome:
    from jess.agents.task_research import research_task  # noqa: PLC0415 - the agents use the commands
    from jess.commands.runs.agents import queue_run  # noqa: PLC0415 - it uses the secrets' client

    await let_go_of_cut(session)
    day, zone = await _today(session)
    wanted = (await to_look_up(session, day, zone)).now
    for each in wanted:
        run_id = await queue_run(session, research_task, NewRun(RunKind.MODEL, "background", item_id=each.id))
        await claim(session, each, run_id, day)
    if not wanted:
        return Outcome(result=RunResult.SILENT, output="No task to look at")
    count = "one task" if len(wanted) == 1 else f"{len(wanted)} tasks"
    return Outcome(result=RunResult.PROGRESS, output=f"Looking at {count} of today")


async def the_routine(session: AsyncSession) -> Routine:
    zone = await home_zone(session)
    return Routine(
        name=NAME,
        label=LABEL,
        script=_script,
        next_time=lambda after: next_night(after, zone),
        needs=(NEEDS_KEY,),
        sources=(Source(name="tasks_to_look_up", marker=_marker),),
        calls_model=True,
    )


async def _read(session: AsyncSession) -> Mapping[str, Routine]:
    return {NAME: await the_routine(session)}


register_kept(Kept(prefix=NAME, read=_read, gone=LABEL))


async def turn_on(session: AsyncSession, now: datetime) -> None:
    """Once a model can be called, with nobody asking for it. Turned off afterwards, it stays off."""
    if await NEEDS_KEY.present(session):
        await try_first(session, await the_routine(session), now)


async def held_by_a_limit(session: AsyncSession, day: date, zone: ZoneInfo) -> list[PartRow]:
    """For the wrap: that nothing is looked up for that day's tasks, when it has some to look at."""
    # Limits are for a month: the first of the next one has room again
    if day.day == 1 or not await is_on(session, NAME) or not (await to_look_up(session, day, zone)).limited:
        return []
    text = "I'm not looking anything up for these tasks tonight: a spending limit is reached"
    return [PartRow(text=text, untrusted=False)]
