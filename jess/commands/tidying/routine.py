"""
The weekly tidying of the brain (D172): Sundays at 05:00 at home, one run for each group of pages that changed.

A week with no change is skipped: no model is called. What a spending limit, a failure or a restart held back is still
to look at the next Sunday.
"""

from collections.abc import Mapping
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.backups.first import try_first
from jess.commands.brain.paths import CORE_FACTS
from jess.commands.brain.recorded import brain_files, in_files, settle
from jess.commands.models.places import NEEDS_PLACE
from jess.commands.runs.leases import NewRun, RunKind
from jess.commands.runs.registry import Kept, Outcome, Routine, RunResult, Source, register_kept
from jess.commands.tidying.looking import changed_since, digests, look, note_looked_at
from jess.commands.tidying.tidying_run import NAME, tidy
from jess.commands.zones import zone_or_utc
from jess.db.brain_models import BrainPage

LABEL = "the tidying of the brain"
_AT, _SUNDAY = time(5), 6
# In one week: the rest waits for the next
MOST_GROUPS = 50


def next_sunday(after: datetime, zone: ZoneInfo, at: time = _AT) -> datetime:
    today = after.astimezone(zone).date()
    first = datetime.combine(today + timedelta(days=_SUNDAY - today.weekday()), at, zone)
    return first if first > after else datetime.combine(first.date() + timedelta(days=7), at, zone)


async def _marker(session: AsyncSession) -> str | None:
    """Unchanged while no page changed: the run is then skipped."""
    pages = await in_files(brain_files(session).pages)
    return None if await changed_since(session, digests(pages)) else "nothing"


async def _script(session: AsyncSession) -> Outcome:
    from jess.commands.runs.agents import queue_run  # noqa: PLC0415 - it uses the secrets' client

    # What you changed by hand is yours before anything looks at it
    await settle(session)
    pages = await in_files(brain_files(session).pages)
    now = digests(pages)
    changed = await changed_since(session, now)
    found = await look(session, pages)
    await note_looked_at(session, {path: now[path] for path in changed if not found.needs_reading(path)})
    groups = found.groups(changed)[:MOST_GROUPS]
    for group in groups:
        state = {"pages": list(group.members), "settles": list(group.settles)}
        await queue_run(session, tidy, NewRun(RunKind.MODEL, "background", state=state))
    if not groups:
        return Outcome(result=RunResult.SILENT, output="Nothing to put in order")
    count = "one group" if len(groups) == 1 else f"{len(groups)} groups"
    return Outcome(result=RunResult.PROGRESS, output=f"Looking at {count} of pages")


async def the_routine(session: AsyncSession) -> Routine:
    zone = await zone_or_utc(session)
    return Routine(
        name=NAME,
        label=LABEL,
        script=_script,
        next_time=lambda after: next_sunday(after, zone),
        needs=(NEEDS_PLACE,),
        sources=(Source(name="brain_pages", marker=_marker),),
        calls_model=True,
    )


async def _read(session: AsyncSession) -> Mapping[str, Routine]:
    return {NAME: await the_routine(session)}


register_kept(Kept(prefix=NAME, read=_read, gone=LABEL))


async def turn_on(session: AsyncSession, now: datetime) -> None:
    """From the brain's first page on, with nobody asking for it. Turned off afterwards, it stays off."""
    written = select(BrainPage.id).where(BrainPage.path != CORE_FACTS).limit(1)
    if (await session.execute(written)).first() and await NEEDS_PLACE.present(session):
        await try_first(session, await the_routine(session), now)
