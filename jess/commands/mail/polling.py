"""
Polling (tech §1.9, §5.1): each mailbox is read every minute or two, in a job of its own, as each calendar account is.

What stops it is the mailbox's own problem: the calendars of the account may still work.
"""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.syncing import INTERVAL, LONGEST_ASKED, LONGEST_WAIT
from jess.commands.mail.finding import find_new, keep
from jess.commands.mail.opening import open_mail
from jess.commands.mail.setup import save_mailbox, set_up_rest
from jess.commands.secrets.client import SecretsClient
from jess.db.connection_models import Connection
from jess.db.mail_models import Mailbox
from jess.jobs import defer, job
from jess.jobs.repeated import forget_ended, queued_values
from jess.providers.problems import ProviderError, RateLimitedError
from jess.settings import get_settings
from shared.sign_in_contract import Permission

_JOB = "mail.read"
_LOCK = "hashtextextended('mail:' || :id, 0)"


@job(name=_JOB)
async def read_mail(session: AsyncSession, connection_id: str) -> None:
    client = SecretsClient(get_settings().secrets)
    try:
        await poll_mailbox(session, client, UUID(connection_id), datetime.now(UTC))
    finally:
        await client.close()


async def queue_due_mail(session: AsyncSession, now: datetime) -> list[UUID]:
    """Queue a job for each mailbox that is due, unless its last one still waits. The accounts."""
    await forget_ended(session, _JOB)
    queued = await queued_values(session, _JOB, "connection_id")
    query = (
        select(Connection.id)
        .outerjoin(Mailbox, Mailbox.connection_id == Connection.id)
        .where(Connection.mail, Connection.granted.contains([Permission.MAIL_READ.value]))
        .where(or_(Mailbox.next_read_at.is_(None), Mailbox.next_read_at <= now))
        .order_by(Connection.id)
    )
    due = [each for each in (await session.execute(query)).scalars() if str(each) not in queued]
    for connection_id in due:
        # The job says when the next one is; this is for one that is cut short
        await save_mailbox(session, connection_id, {"next_read_at": now + INTERVAL})
        await defer(session, read_mail, connection_id=str(connection_id))
    return due


async def wait_for_mail(session: AsyncSession, connection_id: UUID) -> None:
    """Hold the mailbox's reads until the transaction ends."""
    await session.execute(text(f"SELECT pg_advisory_xact_lock({_LOCK})"), {"id": str(connection_id)})


async def poll_mailbox(session: AsyncSession, client: SecretsClient, connection_id: UUID, now: datetime) -> None:
    """Read the mailbox, unless mail was turned off or the account removed meanwhile. One read of each at a time."""
    query = text(f"SELECT pg_try_advisory_xact_lock({_LOCK})")
    if not (await session.execute(query, {"id": str(connection_id)})).scalar_one():
        return
    if not (await session.execute(select(Connection.mail).where(Connection.id == connection_id))).scalar_one_or_none():
        return
    try:
        await set_up_rest(session, client, connection_id, now)
        mail = await open_mail(session, client, connection_id)
        found = await find_new(session, mail, connection_id, now)
    except ProviderError as error:
        await _failed(session, connection_id, error, now)
        return
    await keep(session, connection_id, found.headers)
    if found.error is not None:
        await _failed(session, connection_id, found.error, now)
        return
    # With more to read, at once
    done = {"next_read_at": now, "failures": 0, "problem": None}
    if found.position is not None:
        done |= {"position": found.position, "complete_at": now, "next_read_at": now + INTERVAL}
    await save_mailbox(session, connection_id, done)


async def _failed(session: AsyncSession, connection_id: UUID, error: ProviderError, now: datetime) -> None:
    """Later after each failure in a row, and never before the provider asked."""
    query = select(Mailbox.failures).where(Mailbox.connection_id == connection_id)
    failures = ((await session.execute(query)).scalar_one_or_none() or 0) + 1
    wait = min(INTERVAL * 2 ** min(failures, 10), LONGEST_WAIT)
    if isinstance(error, RateLimitedError) and error.retry_after:
        wait = max(wait, min(timedelta(seconds=error.retry_after), LONGEST_ASKED))
    values = {"next_read_at": now + wait, "failures": failures, "problem": error.problem}
    await save_mailbox(session, connection_id, values)
