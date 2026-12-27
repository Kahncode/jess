"""
Looking back at what you sent (features §16c, tech §5.1): who you wrote to, as far back as you chose.

One job for each account, read again until it is there: each reads the headers of some emails, from the newest to the
oldest, then writes the people, when you were in touch, and the place it reached, all in one transaction. So one cut
short is taken up from the same place, and going further back goes on from where it ended.
"""

import asyncio
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any, Self
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.syncing import INTERVAL, LONGEST_ASKED, LONGEST_WAIT
from jess.commands.connections.broker import contacts_through
from jess.commands.connections.views import read_row
from jess.commands.decisions.views import database_now
from jess.commands.layer import Actor, Command, CommandError, Done, execute
from jess.commands.mail.opening import hold_look_back, open_mail, signed_in_for
from jess.commands.people.from_mail import add_people, people_written
from jess.commands.secrets.client import SecretsClient
from jess.db.connection_models import Connection
from jess.db.contact_models import PeopleLookback
from jess.db.user import require_user
from jess.jobs import Priority, defer, job
from jess.jobs.repeated import forget_ended, queued_values
from jess.providers.contacts import ContactsProvider
from jess.providers.mail import EmailRef, Headers, MailProvider
from jess.providers.problems import Problem, ProviderError, RateLimitedError
from jess.settings import get_settings
from shared.sign_in_contract import Permission

_JOB = "people.look_back"
# Emails read by one job, and by one request beside others
AT_ONCE = 100
_TOGETHER = 8
_SECOND = timedelta(seconds=1)


class Back(StrEnum):
    """How far back. Stored: never rename one."""

    NONE = "none"
    THREE_MONTHS = "three_months"
    YEAR = "year"
    EVERYTHING = "everything"


_REACH = {Back.NONE: timedelta(), Back.THREE_MONTHS: timedelta(days=92), Back.YEAR: timedelta(days=366)}


class LookState(StrEnum):
    # It goes on by itself, also after a `problem` that passes
    LOOKING = "looking"
    DONE = "done"


class LookingBack(BaseModel):
    connection_id: UUID
    back: Back
    state: LookState
    # All you sent since then was read
    reached_at: datetime
    # Where it ends, null for everything
    until: datetime | None
    emails: int
    # How many it added. Those who were there already aren't counted
    people: int
    problem: Problem | None


class MailOffError(CommandError):
    code = "mail_off"

    def __init__(self) -> None:
        super().__init__("I look for people in what you sent, so mail has to be on first")


def _until(back: Back, started_at: datetime) -> datetime | None:
    return None if back is Back.EVERYTHING else started_at - _REACH[back]


def _is_done(back: Back, row: PeopleLookback) -> bool:
    until = _until(back, row.started_at)
    return row.exhausted or (until is not None and row.reached_at <= until)


class LookBack(Command[None]):
    """How far back to look for the people you wrote to. Further than before goes on from there; less adds nobody more."""

    command = "connections.look_back"
    connection_id: UUID
    back: Back

    async def apply(self, session: AsyncSession) -> Done[None]:
        connection = await read_row(session, self.connection_id, lock=True)
        if not connection.mail:
            raise MailOffError
        this = Connection.id == connection.id
        await session.execute(update(Connection).where(this).values(people_back=self.back))
        await _start(session, connection.id, await database_now(session))
        return Done(f"{_SAID[self.back]} in {connection.name}", None, space_id=connection.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.mail.choosing import ChooseMail  # noqa: PLC0415 - turning mail off ends this

        choice = await ChooseMail.example(session)
        await execute(session, choice, actor=Actor.YOU)
        return cls(connection_id=choice.connection_id, back=Back.YEAR)


_SAID = {
    Back.NONE: "Not looking back for people you wrote to",
    Back.THREE_MONTHS: "Looking for the people you wrote to in the last 3 months",
    Back.YEAR: "Looking for the people you wrote to in the last year",
    Back.EVERYTHING: "Looking for everyone you wrote to",
}


async def _start(session: AsyncSession, connection_id: UUID, now: datetime) -> None:
    """Its place, from now back, unless it has one: it is then read again at once."""
    # To the second, as the provider searches
    now = now.replace(microsecond=0) + _SECOND
    row = insert(PeopleLookback).values(
        connection_id=connection_id, user_id=await require_user(session), started_at=now, reached_at=now, next_at=now
    )
    again = {"next_at": func.least(PeopleLookback.next_at, now)}
    await session.execute(row.on_conflict_do_update(index_elements=[PeopleLookback.connection_id], set_=again))


async def list_looking_back(session: AsyncSession) -> list[LookingBack]:
    """For each account you chose it for, the oldest first."""
    query = (
        select(PeopleLookback, Connection.people_back)
        .join(Connection, Connection.id == PeopleLookback.connection_id)
        .where(Connection.people_back.is_not(None))
        .order_by(Connection.created_at, Connection.id)
    )
    return [
        LookingBack(
            connection_id=row.connection_id,
            back=Back(back),
            state=LookState.DONE if _is_done(Back(back), row) else LookState.LOOKING,
            reached_at=row.reached_at,
            until=_until(Back(back), row.started_at),
            emails=row.emails,
            people=row.people,
            problem=Problem(row.problem) if row.problem else None,
        )
        for row, back in (await session.execute(query.execution_options(populate_existing=True))).all()
    ]


async def added_from(session: AsyncSession, connection_id: UUID) -> datetime | None:
    """From when on new mail adds who you write to. None: you haven't said how far back to look yet."""
    query = (
        select(PeopleLookback.started_at)
        .join(Connection, Connection.id == PeopleLookback.connection_id)
        .where(PeopleLookback.connection_id == connection_id, Connection.people_back.is_not(None))
    )
    return (await session.execute(query)).scalar_one_or_none()


async def queue_looking_back(session: AsyncSession, now: datetime) -> list[UUID]:
    """Queue a job for each account that has more to read, unless its last one still waits. The accounts."""
    await forget_ended(session, _JOB)
    queued = await queued_values(session, _JOB, "connection_id")
    query = (
        select(Connection.id, Connection.people_back, PeopleLookback)
        .outerjoin(PeopleLookback, PeopleLookback.connection_id == Connection.id)
        .where(Connection.mail, Connection.people_back.is_not(None))
        .where(Connection.granted.contains([Permission.MAIL_READ.value]))
        .order_by(Connection.id)
    )
    due = []
    for connection_id, back, row in (await session.execute(query)).all():
        if row is None:
            # Chosen, then undone together with what turned mail off
            await _start(session, connection_id, now)
        elif not _is_done(Back(back), row) and row.next_at <= now and str(connection_id) not in queued:
            due.append(connection_id)
            # The job says when the next one is; this is for one that is cut short
            await _save(session, connection_id, {"next_at": now + INTERVAL})
            await defer(session, look_back, connection_id=str(connection_id))
    return due


@job(name=_JOB, priority=Priority.BACKGROUND)
async def look_back(session: AsyncSession, connection_id: str) -> None:
    client = SecretsClient(get_settings().secrets)
    try:
        await look_further(session, client, UUID(connection_id), datetime.now(UTC))
    finally:
        await client.close()


async def look_further(session: AsyncSession, client: SecretsClient, connection_id: UUID, now: datetime) -> None:
    """Read some more, unless it is there, or mail was turned off or the account removed meanwhile."""
    if not await hold_look_back(session, connection_id):
        return
    query = (
        select(PeopleLookback, Connection.people_back, Connection.account_id)
        .join(Connection, Connection.id == PeopleLookback.connection_id)
        .where(PeopleLookback.connection_id == connection_id, Connection.mail)
        .where(Connection.people_back.is_not(None), Connection.account_id.is_not(None))
    )
    found = (await session.execute(query.execution_options(populate_existing=True))).one_or_none()
    if found is None or _is_done(Back(found[1]), found[0]):
        return
    row, back, account_id = found
    assert account_id is not None  # noqa: S101 - asked for above
    until = _until(Back(back), row.started_at)
    try:
        mail = await open_mail(session, client, connection_id)
        refs = await mail.list_sent(row.reached_at, until, AT_ONCE)
        headers = await _headers(mail, refs)
        written = await people_written(session, mail, await contacts_for(session, client, connection_id), headers)
    except ProviderError as error:
        await _failed(session, row, error, now)
        return
    added = await add_people(session, account_id, written, headers)
    aliases = {each.sender.address.lower() for each in headers if each.sent and each.sender}
    values = _reached(row, refs, headers, until) | {
        "emails": row.emails + len(headers),
        "people": row.people + added,
        "own_addresses": sorted({*row.own_addresses, *aliases}),
        "next_at": now,
        "failures": 0,
        "problem": None,
    }
    await _save(session, connection_id, values)


async def contacts_for(session: AsyncSession, client: SecretsClient, connection_id: UUID) -> ContactsProvider | None:
    """The account's contacts, if you allowed them."""
    account = await signed_in_for(session, client, connection_id, Permission.MAIL_READ)
    return contacts_through(client, account) if Permission.CONTACTS_READ in account.granted else None


async def _headers(mail: MailProvider, refs: tuple[EmailRef, ...]) -> list[Headers]:
    """Of those there still are. Any that can't be read stops it: the same ones are asked again later."""
    found: list[Headers] = []
    for start in range(0, len(refs), _TOGETHER):
        together = refs[start : start + _TOGETHER]
        read = await asyncio.gather(*(mail.read_headers(each.external_id) for each in together), return_exceptions=True)
        for each in read:
            if isinstance(each, BaseException):
                raise each
            if each is not None:
                found.append(each)
    return found


def _reached(
    row: PeopleLookback, refs: tuple[EmailRef, ...], headers: list[Headers], until: datetime | None
) -> dict[str, Any]:
    if len(refs) < AT_ONCE:
        # Nothing older, or nothing older you asked for
        return {"exhausted": True} if until is None else {"reached_at": until}
    # Asked again with its whole second, as others may have left in it; never the same place twice
    oldest = min((each.at for each in headers), default=row.reached_at).replace(microsecond=0) + _SECOND
    return {"reached_at": min(oldest, row.reached_at - _SECOND)}


async def _failed(session: AsyncSession, row: PeopleLookback, error: ProviderError, now: datetime) -> None:
    """Later after each failure in a row, and never before the provider asked."""
    failures = row.failures + 1
    wait = min(INTERVAL * 2 ** min(failures, 10), LONGEST_WAIT)
    if isinstance(error, RateLimitedError) and error.retry_after:
        wait = max(wait, min(timedelta(seconds=error.retry_after), LONGEST_ASKED))
    values = {"next_at": now + wait, "failures": failures, "problem": error.problem}
    await _save(session, row.connection_id, values)


async def _save(session: AsyncSession, connection_id: UUID, values: dict[str, Any]) -> None:
    this = PeopleLookback.connection_id == connection_id
    await session.execute(update(PeopleLookback).where(this).values(**values))
