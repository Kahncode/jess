"""
Which week a weekly review plans, by its first day in your formats.

One that comes when your work week ends plans the week after it. One you set a time for, or open yourself, plans the
nearest week still ahead: on a Saturday the next one, on a Monday the one that begins. It is settled as the review
opens, so finishing it days later changes nothing.
"""

from datetime import date, datetime, timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import zone_or_utc
from jess.commands.objectives.weeks import WEEK, in_formats
from jess.commands.routines.schedule import Follows, FollowsHours, Schedule

_DAY = timedelta(days=1)


async def nearest_week(session: AsyncSession, now: datetime) -> date:
    """From the middle of a week on, the next one."""
    day = now.astimezone(await zone_or_utc(session)).date()
    return await in_formats(session, day + _DAY)


async def week_of(session: AsyncSession, schedule: Schedule, for_at: datetime) -> date:
    """The week planned by the review whose time was `for_at`, before you moved it and however late it runs."""
    if isinstance(schedule, FollowsHours) and schedule.follows is Follows.WORK_WEEK_END:
        day = for_at.astimezone(await zone_or_utc(session)).date()
        # `in_formats` gives the week that holds the day three days later: this one is a week from now
        return await in_formats(session, day + WEEK - 3 * _DAY)
    return await nearest_week(session, for_at)
