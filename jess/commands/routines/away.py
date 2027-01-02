"""
What your time off does to routines (tech §3.11): those that bring you something don't run while what they are about is off.

Every routine made of parts brings you something, and those registered in code work quietly, so they go on. What is
passed over is never caught up. On the morning you are back, the return briefing comes in place of the brief.
"""

from collections.abc import Mapping
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.pauses import is_paused
from jess.commands.routines.hours import your_hours
from jess.commands.routines.returning import Return, day_of, returns
from jess.commands.routines.rows import list_routines
from jess.commands.routines.spec import RoutineView, Shipped
from jess.commands.scheduling.spans import Span, merged
from jess.commands.time_off.away import read_away
from jess.db.time_models import Routine


async def held_by_time_off(session: AsyncSession, now: datetime) -> Mapping[str, tuple[Span, ...]]:
    """When each routine doesn't run, by the name it runs as. Only those something holds."""
    away = await read_away(session, now)
    if not away.periods:
        return {}
    routines = [each for each in await list_routines(session) if each.is_on]
    rows = {row.name: row for row in (await session.execute(select(Routine))).scalars()}
    spans = {}
    for each in routines:
        if each.runs_as not in rows:
            continue
        # The briefing comes by what ended, whatever else is still off
        held = () if each.shipped is Shipped.RETURN else away.pauses(each.id, rows[each.runs_as].space_id)
        spans[each.runs_as] = [*held]
    briefing = next((each for each in routines if each.shipped is Shipped.RETURN), None)
    brief = next((each for each in routines if each.shipped is Shipped.BRIEF), None)
    if brief is not None and briefing is not None and _comes(briefing, rows.get(briefing.runs_as)):
        hours = await your_hours(session)
        spans[brief.runs_as] += [day_of(each.at, hours) for each in returns(hours, briefing.schedule, away, now)]
    return {name: merged(each) for name, each in spans.items() if each}


def _comes(routine: RoutineView, row: Routine | None) -> bool:
    return row is not None and not routine.empty and not is_paused(row.paused, row.paused_until)


async def last_return(session: AsyncSession, now: datetime) -> Return | None:
    """What the return briefing tells of: the last time off that is over. None: there was none."""
    briefing = next((each for each in await list_routines(session) if each.shipped is Shipped.RETURN), None)
    if briefing is None:
        return None
    found = returns(await your_hours(session), briefing.schedule, await read_away(session, now), now)
    return next((each for each in reversed(found) if each.until <= now), None)
