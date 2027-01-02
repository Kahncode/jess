"""
"Notes before meetings" (features §14): every 15 minutes, one run for today's meetings that need notes.

With none it is skipped, and no model is called: a meeting with nobody else costs nothing.
"""

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.backups.first import try_first
from jess.commands.meeting_notes.choosing import claim, to_make
from jess.commands.meeting_notes.making import NAME, make_notes
from jess.commands.models.places import NEEDS_PLACE
from jess.commands.runs.leases import NewRun, RunKind
from jess.commands.runs.registry import Outcome, Routine, RunResult, Source, register_routine
from jess.commands.series import clock
from jess.db.calendar_models import CalendarSync

_EVERY = timedelta(minutes=15)


async def _marker(session: AsyncSession) -> str | None:
    """Unchanged while there is nothing to do: the run is then skipped."""
    return None if await to_make(session, clock.now()) else "nothing"


async def _script(session: AsyncSession) -> Outcome:
    from jess.commands.runs.agents import queue_run  # noqa: PLC0415 - it uses the secrets' client

    if not (wanted := await to_make(session, clock.now())):
        return Outcome(result=RunResult.SILENT, output="No meeting needs notes")
    # Someone else's words, read with no tools (tech §1.3)
    run_id = await queue_run(session, make_notes, NewRun(RunKind.MODEL, "background", tainted=True))
    await claim(session, wanted, run_id)
    count = "one meeting" if len(wanted) == 1 else f"{len(wanted)} meetings"
    return Outcome(result=RunResult.PROGRESS, output=f"Making the notes of {count}")


ROUTINE = register_routine(
    Routine(
        name=NAME,
        label="notes before meetings",
        script=_script,
        next_time=lambda after: after + _EVERY,
        needs=(NEEDS_PLACE,),
        sources=(Source(name="meetings_to_note", marker=_marker),),
        calls_model=True,
    )
)


async def turn_on(session: AsyncSession, now: datetime) -> None:
    """Once a calendar was read, with nobody asking for it. Turned off afterwards, it stays off."""
    read = select(CalendarSync.calendar_id).where(CalendarSync.last_read_at.is_not(None)).limit(1)
    if (await session.execute(read)).first():
        await try_first(session, ROUTINE, now)
