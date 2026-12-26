"""The routine of keeping in touch: every quarter of an hour, and skipped while nothing is due (`in_touch`)."""

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.backups.first import try_first
from jess.commands.people.in_touch import catch_up, is_due
from jess.commands.runs.registry import Outcome, Routine, RunResult, Source, register_routine
from jess.commands.series import clock
from jess.db.contact_models import KeepInTouch

_EVERY = timedelta(minutes=15)


async def _marker(session: AsyncSession) -> str | None:
    """Unchanged while there is nothing to do: the run is then skipped."""
    return None if await is_due(session, clock.now()) else "nothing"


async def _script(session: AsyncSession) -> Outcome:
    if not await catch_up(session, clock.now()):
        return Outcome(result=RunResult.SILENT, output="Nobody to get in touch with")
    return Outcome(result=RunResult.PROGRESS, output="Brought your follow-ups on people up to date")


ROUTINE = register_routine(
    Routine(
        name="people.in_touch",
        label="keeping in touch with people",
        script=_script,
        next_time=lambda after: after + _EVERY,
        sources=(Source(name="in_touch", marker=_marker),),
    )
)


async def turn_on(session: AsyncSession, now: datetime) -> None:
    """From the first rhythm you choose, with nobody asking for it. Turned off afterwards, it stays off."""
    if (await session.execute(select(KeepInTouch.id).limit(1))).first():
        await try_first(session, ROUTINE, now)
