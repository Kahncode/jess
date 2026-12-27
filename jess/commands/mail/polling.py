"""
Polling (tech §1.9, §5.1): each mailbox is read every minute or two, in a job of its own, as each calendar account is.

What stops it is the mailbox's own problem: the calendars of the account may still work.
"""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.syncing import INTERVAL, LONGEST_ASKED, LONGEST_WAIT
from jess.commands.mail.finding import Found, find_new, keep, missing, read_labelled
from jess.commands.mail.opening import hold_mail, open_mail
from jess.commands.mail.setup import save_mailbox, set_up_rest
from jess.commands.mail_follow_ups.keeping import after_reading
from jess.commands.mail_replies.following import follow_later, mark_untrusted, sent_by_jess
from jess.commands.people.from_mail import Written, add_people, people_written
from jess.commands.people.looking_back import added_from, contacts_for
from jess.commands.secrets.client import SecretsClient
from jess.db.connection_models import Connection
from jess.db.mail_models import Mailbox
from jess.jobs import defer, job
from jess.jobs.repeated import forget_ended, queued_values
from jess.providers.mail import Headers, MailProvider
from jess.providers.problems import ProviderError, RateLimitedError
from jess.settings import get_settings
from shared.mail_contract import MailLabel
from shared.sign_in_contract import Permission

_JOB = "mail.read"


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


async def poll_mailbox(session: AsyncSession, client: SecretsClient, connection_id: UUID, now: datetime) -> None:
    """Read the mailbox, unless mail was turned off or the account removed meanwhile. One read of each at a time."""
    if not await hold_mail(session, connection_id):
        return
    if not (await session.execute(select(Connection.mail).where(Connection.id == connection_id))).scalar_one_or_none():
        return
    try:
        await set_up_rest(session, client, connection_id, now)
        before = await _position(session, connection_id)
        mail = await open_mail(session, client, connection_id)
        found = await find_new(session, mail, connection_id, now)
        ids = {each.ref.external_id: each.ref.thread_id for each in found.headers if each.sent}
        by_jess = await sent_by_jess(session, connection_id, ids)
        yours = tuple(each for each in found.headers if each.ref.external_id not in by_jess)
        # Once all that is new is found: what was read before that is kept, whatever the labels' reads come to
        labelled = await read_labelled(mail) if found.position not in {None, before} else None
        marked = await missing(session, mail, connection_id, labelled, found.headers)
        written = await _new_people(session, client, connection_id, mail, yours)
    except ProviderError as error:
        await _failed(session, connection_id, error, now)
        return
    kept = (*found.headers, *marked)
    await keep(session, connection_id, kept)
    await mark_untrusted(session, connection_id, by_jess)
    await _note_people(session, connection_id, written, found.headers)
    threads = {label: {each.thread_id for each in refs} for label, refs in labelled.items()} if labelled else None
    await after_reading(session, connection_id, [each.ref.external_id for each in kept], threads)
    await _follow_labels(session, connection_id, found)
    if found.error is not None:
        await _failed(session, connection_id, found.error, now)
        return
    await follow_later(session, connection_id)
    # With more to read, at once
    done = {"next_read_at": now, "failures": 0, "problem": None}
    if found.position is not None:
        done |= {"position": found.position, "complete_at": now, "next_read_at": now + INTERVAL}
    await save_mailbox(session, connection_id, done)


async def _follow_labels(session: AsyncSession, connection_id: UUID, found: Found) -> None:
    from jess.commands.going_through.starting import follow_labels  # noqa: PLC0415 - the sources use the mail

    has_it = {each.ref.thread_id for each in found.headers if MailLabel.TASK in each.labels}
    grown = {each.ref.thread_id for each in found.headers}
    await follow_labels(session, connection_id, has_it | found.labelled, grown)


async def _position(session: AsyncSession, connection_id: UUID) -> str | None:
    query = select(Mailbox.position).where(Mailbox.connection_id == connection_id)
    return (await session.execute(query)).scalar_one_or_none()


async def _new_people(
    session: AsyncSession, client: SecretsClient, connection_id: UUID, mail: MailProvider, found: tuple[Headers, ...]
) -> tuple[Written, ...]:
    """Who you wrote to since you said how far back to look: what is older is the look back's."""
    since = await added_from(session, connection_id)
    sent = [each for each in found if each.sent and since is not None and each.at >= since]
    if not sent:
        return ()
    return await people_written(session, mail, await contacts_for(session, client, connection_id), sent)


async def _note_people(
    session: AsyncSession, connection_id: UUID, written: tuple[Written, ...], found: tuple[Headers, ...]
) -> None:
    query = select(Connection.account_id).where(Connection.id == connection_id)
    if found and (account_id := (await session.execute(query)).scalar_one_or_none()) is not None:
        await add_people(session, account_id, written, found)


async def _failed(session: AsyncSession, connection_id: UUID, error: ProviderError, now: datetime) -> None:
    """Later after each failure in a row, and never before the provider asked."""
    query = select(Mailbox.failures).where(Mailbox.connection_id == connection_id)
    failures = ((await session.execute(query)).scalar_one_or_none() or 0) + 1
    wait = min(INTERVAL * 2 ** min(failures, 10), LONGEST_WAIT)
    if isinstance(error, RateLimitedError) and error.retry_after:
        wait = max(wait, min(timedelta(seconds=error.retry_after), LONGEST_ASKED))
    values = {"next_read_at": now + wait, "failures": failures, "problem": error.problem}
    await save_mailbox(session, connection_id, values)
