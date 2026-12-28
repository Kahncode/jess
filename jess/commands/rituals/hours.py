"""Your windows as the rituals follow them, read from their rows."""

from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import zone_or_utc
from jess.commands.objectives.weeks import first_weekday
from jess.commands.rituals.schedule import NamedHours, YourHours
from jess.commands.rituals.spec import RitualView
from jess.commands.scheduling.windows import list_windows
from jess.commands.settings import read_settings


async def your_hours(session: AsyncSession) -> YourHours:
    zone = await zone_or_utc(session)
    windows = [
        NamedHours(each.hours, ZoneInfo(each.time_zone) if each.time_zone else zone, each.work)
        for each in await list_windows(session)
    ]
    settings = await read_settings(session)
    return YourHours(zone, tuple(windows), first_weekday(settings.locale, settings.region_override))


def next_run(hours: YourHours, ritual: RitualView, after: datetime) -> datetime | None:
    """The first time it runs after this moment. None: its days have no time for it, or it has nothing on."""
    return None if ritual.empty else hours.next_time(ritual.schedule, after)
