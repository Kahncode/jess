"""
Your calendars as they are now, before anything is planned: every account synced, and what you changed taken over.

It fails closed: `RefusedError` when one can't be read, so nothing is planned, placed or moved.
"""

from contextlib import AbstractAsyncContextManager, nullcontext
from dataclasses import replace
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.busy import BusyRefused, busy_time
from jess.commands.calendars.jess_calendar import jess_calendar
from jess.commands.calendars.syncing import UnreadCalendar
from jess.commands.planning.following import follow_google
from jess.commands.planning.gathering import LOOK_AHEAD, Gathered, Horizon
from jess.commands.planning.result import Refusal, RefusedError, WhyRefused
from jess.commands.planning.trips import with_travel
from jess.commands.secrets.client import SecretsClient
from jess.jobs import Work
from jess.providers.events import Period
from jess.providers.problems import ProviderError


async def refresh(work: Work | AsyncSession, client: SecretsClient, now: datetime) -> None:
    """
    In a job, each step in a transaction of its own: what one that waits for a provider wrote is told once it ends.

    Outside the run that asked, if one did: what you changed in Google is yours, and undoing its turn leaves it.
    """

    def step() -> AbstractAsyncContextManager[AsyncSession]:
        return work.outside_run().transaction() if isinstance(work, Work) else nullcontext(work)

    async with step() as session:
        starts_at = (await Horizon.read(session, now)).starts_at
        busy = await busy_time(session, client, Period(starts_at=starts_at, ends_at=now + LOOK_AHEAD), now)
    if isinstance(busy, BusyRefused):
        raise RefusedError(Refusal(why=WhyRefused.CALENDAR_UNREAD, unread=busy.unread))
    async with step() as session:
        calendar = await jess_calendar(session)
        try:
            await follow_google(session, client, now)
        except ProviderError as error:
            unread = UnreadCalendar(account=calendar.external_id if calendar else "", problem=error.problem)
            raise RefusedError(Refusal(why=WhyRefused.CALENDAR_UNREAD, unread=(unread,))) from error


async def get_around(session: AsyncSession, client: SecretsClient, gathered: Gathered) -> Gathered:
    """With the time to get around, as a replan counts it. Never compare it with what is gathered again."""
    return replace(gathered, week=await with_travel(session, client, gathered.week, gathered.places))
