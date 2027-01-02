"""Your windows as the routines follow them, read from their rows."""

from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.objectives.weeks import first_weekday
from jess.commands.routines.returning import returns
from jess.commands.routines.schedule import NamedHours, YourHours
from jess.commands.routines.spec import RoutineView, Shipped
from jess.commands.scheduling.windows import list_windows
from jess.commands.series import clock
from jess.commands.settings import read_settings
from jess.commands.time_off.away import read_away
from jess.commands.zones import zone_or_utc


async def your_hours(session: AsyncSession) -> YourHours:
    zone = await zone_or_utc(session)
    windows = [
        NamedHours(each.hours, ZoneInfo(each.time_zone) if each.time_zone else zone, each.work)
        for each in await list_windows(session)
    ]
    settings = await read_settings(session)
    away = await read_away(session, clock.now())
    return YourHours(zone, tuple(windows), first_weekday(settings.locale, settings.region_override), away)


def next_run(hours: YourHours, routine: RoutineView, after: datetime) -> datetime | None:
    """The first time it runs after this moment. None: its days have no time for it, or it has nothing to do."""
    if routine.rests:
        return None
    if routine.shipped is Shipped.RETURN:
        back = returns(hours, routine.schedule, hours.away, after) if hours.away else []
        return next((each.at for each in back if each.at > after), None)
    return hours.next_time(routine.schedule, after)
