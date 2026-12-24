"""
Settling the writes that were cut short (tech §3.6): a stop, or no answer, left them in the journal.

Each is checked against the provider, never made again: what was written is taken back, since nothing in Jess records it.
"""

from datetime import UTC, datetime

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars import journal
from jess.commands.calendars.events import Providers, TakenBack
from jess.commands.calendars.writes import Left
from jess.commands.calendars.writing import tell_left
from jess.commands.secrets.client import SecretsClient
from jess.jobs import defer, job
from jess.providers.problems import ProviderError
from jess.settings import get_settings

_JOB = "calendars.settle_writes"
_QUEUED = text("SELECT 1 FROM procrastinate_jobs WHERE task_name = :task AND status IN ('todo', 'doing') LIMIT 1")


@job(name=_JOB)
async def settle_writes(session: AsyncSession) -> None:
    client = SecretsClient(get_settings().secrets)
    try:
        await settle(session, client, datetime.now(UTC))
    finally:
        await client.close()


async def settle(session: AsyncSession, client: SecretsClient, now: datetime) -> None:
    """Take back what was written and never recorded. What the provider doesn't say yet waits for the next time."""
    if not await journal.try_lock_writes(session):
        return
    states, left, unknown = {}, [], []
    for write in await journal.open_writes(session, now):
        try:
            providers = await Providers.of(session, client, {write.calendar.account_id})
            back = await providers.take_back(write)
        except ProviderError:
            back = TakenBack(Left.UNKNOWN)
        await journal.version_follows(session, write.calendar.external_id, write.event_id, write.etag_before, back.etag)
        why = back.left
        if why is Left.UNKNOWN:
            unknown.append(write.id)
            continue
        states[write.id] = "taken_back" if why is None else "left"
        if why is not None:
            left.append(write.left(why))
    await journal.close(session, states, now)
    await journal.check_later(session, unknown, now)
    if left:
        await tell_left(session, left)


async def queue_settling(session: AsyncSession, now: datetime) -> bool:
    """Queue the job when a write waits to be checked, unless it is queued. Whether it was."""
    if not await journal.open_writes(session, now) or (await session.execute(_QUEUED, {"task": _JOB})).first():
        return False
    await defer(session, settle_writes)
    return True
