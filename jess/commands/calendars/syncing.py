"""
Syncing accounts (tech §2.3): the copy of their calendars, brought up to date with the provider.

One sync at a time for each account, under a lock. All requests are made before anything is written: a transaction that
wrote holds back the live stream until it ends (`jess.db.events`), so none waits for a provider after its first write.
"""

import asyncio
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.reading import AccountRead, period_to_copy, read_account
from jess.commands.calendars.saving import save_events, save_problem, your_addresses
from jess.commands.connections.broker import calendars_through
from jess.commands.connections.commands import RecordProblem, SaveCalendars
from jess.commands.connections.incidents import follow_health
from jess.commands.connections.reading import events_refused, save_reading, signed_in
from jess.commands.connections.views import read_row
from jess.commands.layer import Actor, execute
from jess.commands.secrets.client import SecretsClient
from jess.commands.secrets.refusals import SecretsUnavailableError, VaultCannotOpenError
from jess.commands.zones import zone_or_utc
from jess.db.calendar_models import CalendarSync
from jess.db.connection_models import CalendarRow, Connection, ConnectionRead
from jess.providers.calendars import CalendarProvider
from jess.providers.problems import (
    LASTING,
    OF_ONE_CALENDAR,
    Problem,
    ProviderError,
    RateLimitedError,
    UnreachableError,
)
from shared.sign_in_contract import SignedInAccount

# Between two reads of an account that work
INTERVAL = timedelta(seconds=90)
# The longest wait after failures in a row; a provider that asks for more gets it, up to a day
LONGEST_WAIT, LONGEST_ASKED = timedelta(minutes=15), timedelta(days=1)
# Each calendar is read whole once a night, at the first read after this time where you are
NIGHT = time(4)
_LOCK = "hashtextextended('calendars:' || :id, 0)"


class UnreadCalendar(BaseModel):
    """A calendar that couldn't be read, and why."""

    account: str
    # None: the account's list itself was never read
    calendar_id: UUID | None = None
    calendar: str | None = None
    problem: Problem


@dataclass(frozen=True)
class _Ready:
    """What the reading of an account needs, or what already stops it."""

    connection_id: UUID
    provider: CalendarProvider | None = None
    account: SignedInAccount | None = None
    tokens: Mapping[str, str] | None = None
    error: ProviderError | None = None
    # The provider asked to wait and the wait isn't over: nothing is asked, and nothing new is learned
    waiting: bool = False


async def try_lock(session: AsyncSession, connection_id: UUID) -> bool:
    """Whether no other sync of the account is under way. It is then this transaction's, until it ends."""
    query = text(f"SELECT pg_try_advisory_xact_lock({_LOCK})")
    return bool((await session.execute(query, {"id": str(connection_id)})).scalar_one())


async def wait_for_syncs(session: AsyncSession, connection_ids: Iterable[UUID]) -> list[UUID]:
    """Hold each account's syncs until the transaction ends. Those still connected once the ones under way are over."""
    ids = sorted(connection_ids)
    for connection_id in ids:  # in one order, so two syncs never wait for each other
        await session.execute(text(f"SELECT pg_advisory_xact_lock({_LOCK})"), {"id": str(connection_id)})
    return sorted((await session.execute(select(Connection.id).where(Connection.id.in_(ids)))).scalars())


async def sync_accounts(
    session: AsyncSession, client: SecretsClient, connection_ids: Iterable[UUID], now: datetime
) -> list[UnreadCalendar]:
    """Read each account now, all at once, and save what it gave. The calendars that couldn't be read."""
    ids = await wait_for_syncs(session, connection_ids)
    night = _last_night(now, await zone_or_utc(session))
    ready = [await _prepare(session, client, connection_id, now, night) for connection_id in ids]
    reads = await asyncio.gather(*(_read(each, now) for each in ready))
    unread, changed = [], False
    for account, read in zip(ready, reads, strict=True):
        if not account.waiting:
            changed |= await _save(session, account.connection_id, read, now)
        unread += await _unread(session, account.connection_id, read)
    if changed:
        await session.execute(text("SELECT jess_calendar_changed()"))
    await _follow_travel(session, now)
    await _follow_review(session, now)
    await _note_meetings(session, now)
    await _close_agreed(session)
    await _follow_offers(session, now)
    await _look_for_time_off(session, now)
    await _follow_trips(session, now)
    return unread


def _last_night(now: datetime, zone: ZoneInfo) -> datetime:
    here = now.astimezone(zone)
    night = datetime.combine(here.date(), NIGHT, zone)
    return night if night <= here else datetime.combine(here.date() - timedelta(days=1), NIGHT, zone)


async def _prepare(
    session: AsyncSession, client: SecretsClient, connection_id: UUID, now: datetime, night: datetime
) -> _Ready:
    waits = select(ConnectionRead.wait_until).where(ConnectionRead.connection_id == connection_id)
    wait_until = (await session.execute(waits)).scalar_one_or_none()
    if wait_until is not None and wait_until > now:
        return _Ready(connection_id, error=RateLimitedError(), waiting=True)
    try:
        account = await signed_in(session, client, await read_row(session, connection_id))
    except ProviderError as error:
        return _Ready(connection_id, error=error)
    except SecretsUnavailableError, VaultCannotOpenError:
        return _Ready(connection_id, error=UnreachableError())
    query = (
        select(CalendarRow.external_id, CalendarSync.token)
        .join(CalendarSync, CalendarSync.calendar_id == CalendarRow.id)
        .where(CalendarRow.connection_id == connection_id)
        .where(CalendarSync.token.is_not(None), CalendarSync.whole_read_at >= night)
    )
    tokens = {external_id: token for external_id, token in (await session.execute(query)).all() if token}
    return _Ready(connection_id, calendars_through(client, account), account, tokens)


async def _read(ready: _Ready, now: datetime) -> AccountRead:
    if ready.provider is None or ready.account is None:
        return AccountRead(error=ready.error or UnreachableError())
    refused = events_refused(ready.account)
    return await read_account(ready.provider, ready.tokens or {}, period_to_copy(now), refused)


async def _save(session: AsyncSession, connection_id: UUID, read: AccountRead, now: datetime) -> bool:
    """Whether open screens have something new to show."""
    stopped = _stopped(read)
    news = await _plan_next(session, connection_id, stopped, now, listed=read.calendars is not None)
    if read.calendars is None:
        if stopped is not None and stopped.problem in LASTING:
            await execute(
                session, RecordProblem(connection_id=connection_id, problem=stopped.problem), actor=Actor.JESS
            )
            await follow_health(session, connection_id)
        return news
    problem = stopped.problem if stopped else None
    saved = SaveCalendars(connection_id=connection_id, read=read.calendars, problem=problem)
    await execute(session, saved, actor=Actor.JESS)
    await follow_health(session, connection_id)
    changed = 0
    yours = await your_addresses(session)
    for calendar in await _calendars(session, connection_id):
        match read.events[calendar.external_id]:
            case ProviderError() as error:
                news |= await save_problem(session, calendar, error)
            case got:
                saved_events = await save_events(session, calendar, got, yours, now)
                news |= saved_events.news
                changed += saved_events.changed
                await _follow(session, calendar.external_id, now)
                await _follow_time_off(session, calendar.id)
    if changed:
        this = ConnectionRead.connection_id == connection_id
        await session.execute(update(ConnectionRead).where(this).values(changed=ConnectionRead.changed + changed))
    return news


async def _follow(session: AsyncSession, external_id: str, now: datetime) -> None:
    from jess.commands.planning.following import queue_following  # noqa: PLC0415 - it uses the syncs

    await queue_following(session, external_id, now)


async def _follow_time_off(session: AsyncSession, calendar_id: UUID) -> None:
    from jess.commands.time_off.following import follow_events  # noqa: PLC0415 - it reads the copy the syncs write

    await follow_events(session, calendar_id)


async def _follow_review(session: AsyncSession, now: datetime) -> None:
    from jess.commands.reviews.keeping_time import queue_time_after_sync  # noqa: PLC0415 - it uses the syncs

    await queue_time_after_sync(session, now)


async def _follow_travel(session: AsyncSession, now: datetime) -> None:
    from jess.commands.travel.following import queue_travel  # noqa: PLC0415 - it uses the syncs

    await queue_travel(session, now)


async def _note_meetings(session: AsyncSession, now: datetime) -> None:
    from jess.commands.people.history import note_meetings  # noqa: PLC0415 - it reads the copy the syncs write

    await note_meetings(session, now)


async def _follow_offers(session: AsyncSession, now: datetime) -> None:
    from jess.commands.free_times.offers import follow_offers  # noqa: PLC0415 - as above

    await follow_offers(session, now)


async def _look_for_time_off(session: AsyncSession, now: datetime) -> None:
    from jess.commands.time_off.looking import look_for_time_off  # noqa: PLC0415 - as above

    await look_for_time_off(session, now)


async def _follow_trips(session: AsyncSession, now: datetime) -> None:
    from jess.commands.trips.following import follow_trips  # noqa: PLC0415 - as above

    await follow_trips(session, now)


async def _close_agreed(session: AsyncSession) -> None:
    from jess.commands.mail_meetings.closing import close_arrived  # noqa: PLC0415 - as above

    await close_arrived(session)


def _stopped(read: AccountRead) -> ProviderError | None:
    """What stopped the whole account: never one calendar's own problem, which leaves the others at their pace."""
    if read.error is not None:
        return read.error
    errors = [each for each in read.events.values() if isinstance(each, ProviderError)]
    return next((error for error in errors if error.problem not in OF_ONE_CALENDAR), None)


async def _plan_next(
    session: AsyncSession, connection_id: UUID, stopped: ProviderError | None, now: datetime, *, listed: bool
) -> bool:
    """When the account is read next: later after each failure in a row. Whether its problem isn't the one it had."""
    query = select(ConnectionRead.failures, ConnectionRead.problem).where(ConnectionRead.connection_id == connection_id)
    before = (await session.execute(query)).one_or_none()
    problem = stopped.problem if stopped else None
    failures = (before.failures if before else 0) + 1 if stopped else 0
    wait = min(INTERVAL * 2 ** min(failures, 10), LONGEST_WAIT)
    limited = isinstance(stopped, RateLimitedError)
    if isinstance(stopped, RateLimitedError) and stopped.retry_after:
        wait = max(wait, min(timedelta(seconds=stopped.retry_after), LONGEST_ASKED))
    values = {
        "next_read_at": now + wait,
        "failures": failures,
        "problem": problem,
        "wait_until": now + wait if limited else None,
    }
    await save_reading(session, connection_id, values | ({"last_read_at": now} if listed else {}))
    return (before.problem if before else None) != problem


async def _calendars(session: AsyncSession, connection_id: UUID) -> list[CalendarRow]:
    query = select(CalendarRow).where(CalendarRow.connection_id == connection_id).order_by(CalendarRow.id)
    return list((await session.execute(query.execution_options(populate_existing=True))).scalars())


async def _unread(session: AsyncSession, connection_id: UUID, read: AccountRead) -> list[UnreadCalendar]:
    account = (await read_row(session, connection_id)).name
    calendars = await _calendars(session, connection_id)
    if read.error is not None and not calendars:
        return [UnreadCalendar(account=account, problem=read.error.problem)]
    unread = []
    for each in calendars:
        failed = read.error or read.events[each.external_id]
        if isinstance(failed, ProviderError):
            unread.append(
                UnreadCalendar(account=account, calendar_id=each.id, calendar=each.name, problem=failed.problem)
            )
    return unread
