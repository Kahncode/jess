"""
"Finding your trips" (features §7b): every 15 minutes, one run when a travel event is new or changed.

With none it is skipped, and no model is called.
"""

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.backups.first import try_first
from jess.commands.models.places import NEEDS_PLACE
from jess.commands.runs.leases import NewRun, RunKind
from jess.commands.runs.registry import Outcome, Routine, RunResult, Source, register_routine
from jess.commands.series import clock
from jess.commands.trips.finding import is_new, travels
from jess.commands.trips.look_run import NAME, look_for_trips
from jess.commands.zones import NoTimeZoneError, home_zone
from jess.db.calendar_models import CalendarSync

_EVERY = timedelta(minutes=15)


async def _is_any(session: AsyncSession) -> bool:
    try:
        home = await home_zone(session)
    except NoTimeZoneError:
        return False
    return await is_new(session, await travels(session, home, clock.now()))


async def _marker(session: AsyncSession) -> str | None:
    """Unchanged while there is nothing to read: the run is then skipped."""
    return None if await _is_any(session) else "nothing"


async def _script(session: AsyncSession) -> Outcome:
    from jess.commands.runs.agents import queue_run  # noqa: PLC0415 - it uses the secrets' client

    if not await _is_any(session):
        return Outcome(result=RunResult.SILENT, output="No travel in your calendars is new")
    # Someone else's words, read with no tools (tech §1.3)
    await queue_run(session, look_for_trips, NewRun(RunKind.MODEL, "background", tainted=True))
    return Outcome(result=RunResult.PROGRESS, output="Looking for trips in your calendars")


ROUTINE = register_routine(
    Routine(
        name=NAME,
        label="finding your trips",
        script=_script,
        next_time=lambda after: after + _EVERY,
        needs=(NEEDS_PLACE,),
        sources=(Source(name="travel_to_read", marker=_marker),),
        calls_model=True,
    )
)


async def turn_on(session: AsyncSession, now: datetime) -> None:
    """Once a calendar was read, with nobody asking for it. Turned off afterwards, it stays off."""
    read = select(CalendarSync.calendar_id).where(CalendarSync.last_read_at.is_not(None)).limit(1)
    if (await session.execute(read)).first():
        await try_first(session, ROUTINE, now)
