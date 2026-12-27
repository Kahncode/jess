"""Your windows as the rituals follow them, read from their rows."""

from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import zone_or_utc
from jess.commands.rituals.schedule import NamedHours, YourHours
from jess.commands.scheduling.windows import list_windows


async def your_hours(session: AsyncSession) -> YourHours:
    zone = await zone_or_utc(session)
    windows = [
        NamedHours(each.hours, ZoneInfo(each.time_zone) if each.time_zone else zone, each.work)
        for each in await list_windows(session)
    ]
    return YourHours(zone, tuple(windows))
