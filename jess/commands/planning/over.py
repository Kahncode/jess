"""The days longer than your limit in the plan as it is now (D205), whoever moved a block or a meeting since."""

from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.markers import changes_marker
from jess.commands.planning.gathering import Gathered, gather, task_block
from jess.commands.planning.reporting import day_over_limit
from jess.commands.planning.result import DayOverLimit, RefusedError
from jess.commands.series.engine import NoTimeZoneError
from jess.solver.over import over_limits


async def read_over_limit(session: AsyncSession, now: datetime) -> list[DayOverLimit] | None:
    """Those not over yet, from Jess's copy of your calendars. None while that can't tell."""
    if await changes_marker(session) is None:
        return None
    try:
        gathered = await gather(session, now, own_words=False)
    except NoTimeZoneError, RefusedError:
        return None
    return days_over(gathered)


def days_over(gathered: Gathered) -> list[DayOverLimit]:
    """What you pinned, and what is no longer to do, was there already, as the meetings were. All else is the plan's."""
    to_do = {each.id for each in gathered.week.tasks if each.minutes is not None}
    here = (*gathered.movable, *gathered.staying)
    planned = {each.id for each in here if each.kind == "work" and not each.pinned and each.item_id in to_do}
    blocks = {
        "current": tuple(task_block(each) for each in here if each.id in planned),
        "pinned": tuple(task_block(each) for each in gathered.staying if each.id not in planned),
    }
    today = gathered.week.now.astimezone(gathered.horizon.zone).date()
    found = [day_over_limit(gathered, each) for each in over_limits(gathered.week.model_copy(update=blocks))]
    return [each for each in found if each.day >= today and each.because]
