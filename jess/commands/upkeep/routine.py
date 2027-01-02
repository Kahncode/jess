"""
The upkeep of the scripts and the skills (tech §4.6): Sundays at 04:00 at home, each month, or never, as you set it.

One run for the scripts, then one for the skills. Code looks each time, as packages and what checks the scripts change
without them, but a model is asked only about what changed since, or fails: a week with no change calls none.
"""

from collections.abc import Mapping
from datetime import datetime, time
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.backups.first import try_first
from jess.commands.followers import follow_tables
from jess.commands.models.places import NEEDS_PLACE
from jess.commands.runs.agents import queue_run
from jess.commands.runs.leases import NewRun, RunKind
from jess.commands.runs.next_time import keep_next_time
from jess.commands.runs.registry import Kept, Outcome, Routine, RunResult, register_kept
from jess.commands.settings import Upkeep, read_settings
from jess.commands.tidying.routine import next_sunday
from jess.commands.upkeep.asking import NAME
from jess.commands.upkeep.scripts_run import keep_scripts
from jess.commands.zones import zone_or_utc
from jess.db.library_models import LibraryFile
from jess.db.skill_models import SkillRow
from jess.library.tree import SCRIPTS

LABEL = "the upkeep of scripts and skills"
_AT = time(4)
_A_WEEK = 7


def next_upkeep(often: Upkeep, after: datetime, zone: ZoneInfo) -> datetime | None:
    """A Sunday, or the first of the month."""
    if often is Upkeep.OFF:
        return None
    found = next_sunday(after, zone, _AT)
    while often is Upkeep.MONTHLY and found.day > _A_WEEK:
        found = next_sunday(found, zone, _AT)
    return found


async def _script(session: AsyncSession) -> Outcome:
    if not await _is_there_any(session):
        return Outcome(result=RunResult.SILENT, output="No script and no skill of yours to keep in order")
    await queue_run(session, keep_scripts, NewRun(RunKind.MODEL, "background"))
    return Outcome(result=RunResult.SILENT, output="Looking over the scripts, then the skills")


async def _is_there_any(session: AsyncSession) -> bool:
    """A script, or a skill that doesn't come with Jess."""
    scripts = select(LibraryFile.id).where(LibraryFile.path.startswith(SCRIPTS), LibraryFile.description.is_not(None))
    ours = scripts.where(LibraryFile.in_use.is_not(None), LibraryFile.takes.is_not(None))
    skills = select(SkillRow.id).where(SkillRow.text.is_not(None), SkillRow.shipped_text.is_(None))
    return any([(await session.execute(each.limit(1))).first() is not None for each in (ours, skills)])


async def the_routine(session: AsyncSession) -> Routine:
    zone, often = await zone_or_utc(session), (await read_settings(session)).upkeep
    return Routine(
        name=NAME,
        label=LABEL,
        script=_script,
        next_time=lambda after: next_upkeep(often, after, zone),
        needs=(NEEDS_PLACE,),
        calls_model=True,
    )


async def _read(session: AsyncSession) -> Mapping[str, Routine]:
    return {NAME: await the_routine(session)}


register_kept(Kept(prefix=NAME, read=_read, gone=LABEL))


async def turn_on(session: AsyncSession, now: datetime) -> None:
    """From the first script or skill on, with nobody asking for it. Turned off afterwards, it stays off."""
    if (await read_settings(session)).upkeep is Upkeep.OFF or not await _is_there_any(session):
        return
    if await NEEDS_PLACE.present(session):
        await try_first(session, await the_routine(session), now)


async def _follow_settings(session: AsyncSession) -> None:
    await keep_next_time(session, NAME, (await the_routine(session)).next_time)


follow_tables({"settings", "trips"}, _follow_settings)
