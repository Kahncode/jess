"""
When you were in touch with whom (features §16c, tech §2.2): one row per email, and per meeting that ended.

Written by code from the headers of your mail and the copy of your calendars, never by a model, and only for the
addresses of people and companies you have. One that is only claimed gets its rows too, but they count for nobody
until you confirm it.
"""

import uuid
from collections.abc import Iterable, Sequence
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import Text, any_, delete, func, literal, or_, select, text
from sqlalchemy.dialects.postgresql import ARRAY, insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import times_of
from jess.commands.zones import zone_or_utc
from jess.db.calendar_models import CalendarEventRow, CalendarSync
from jess.db.connection_models import CalendarRow, Connection
from jess.db.contact_models import ContactMade
from jess.db.mail_models import EmailRow
from jess.db.people_models import ContactAddress
from jess.db.user import require_user
from jess.providers.calendars import Role
from jess.providers.events import Reply
from jess.providers.mail import Headers

# Rows written at once, below what one statement may hold
_AT_ONCE = 1000
# A whole day is another moment in each time zone: near where its copy starts, a meeting is left as it is
_EDGE = timedelta(days=1)


async def lock_people(session: AsyncSession) -> None:
    """Until the transaction ends: two accounts read at once never both add someone."""
    lock = text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))")
    await session.execute(lock, {"key": f"people:{await require_user(session)}"})


async def _of_someone(session: AsyncSession, addresses: Iterable[str]) -> set[str]:
    """Those that are a person's or a company's, in lower case."""
    address = func.lower(ContactAddress.address)
    query = select(address).where(
        ContactAddress.channel == "email", address == any_(literal(sorted(set(addresses)), ARRAY(Text)))
    )
    return set((await session.execute(query)).scalars())


async def _write(session: AsyncSession, rows: Sequence[dict[str, Any]]) -> None:
    there = await _of_someone(session, (each["address"] for each in rows))
    user_id = await require_user(session)
    kept = [{"id": uuid.uuid7(), "user_id": user_id} | each for each in rows if each["address"] in there]
    for start in range(0, len(kept), _AT_ONCE):
        await session.execute(insert(ContactMade).values(kept[start : start + _AT_ONCE]).on_conflict_do_nothing())


def _email(account_id: str, thread_id: str, email_id: str, at: datetime) -> dict[str, Any]:
    return {"channel": "email", "account_id": account_id, "thread_id": thread_id, "email_id": email_id, "at": at}


async def note_mail(session: AsyncSession, account_id: str, found: Iterable[Headers]) -> None:
    """What the headers say of who you were in touch with. A machine's email is no contact."""
    rows = []
    for each in found:
        if each.automatic:
            continue
        of = _email(account_id, each.ref.thread_id, each.ref.external_id, each.at)
        people = (*each.to, *each.cc) if each.sent else (each.sender,) if each.sender else ()
        direction = "sent" if each.sent else "received"
        rows += [of | {"address": one.lower(), "direction": direction} for one in {who.address for who in people}]
    await _write(session, rows)


async def note_kept(session: AsyncSession, addresses: Iterable[str]) -> None:
    """The emails already found with these addresses, which weren't anybody's until now."""
    wanted = sorted({each.lower() for each in addresses})
    ours, email = literal(wanted, ARRAY(Text)), EmailRow
    to = email.to_addresses.concat(email.cc_addresses)
    query = (
        select(Connection.account_id, email.thread_id, email.external_id, email.at, email.sent, email.sender, to)
        .join(Connection, Connection.id == email.connection_id)
        .where(~email.automatic, Connection.account_id.is_not(None))
        .where(or_(email.sent & to.op("&&")(ours), ~email.sent & (func.lower(email.sender) == any_(ours))))
    )
    rows = []
    for account_id, thread_id, email_id, at, sent, sender, written_to in await session.execute(query):
        assert account_id is not None  # noqa: S101 - asked for above
        people = {each.lower() for each in written_to} & set(wanted) if sent else {(sender or "").lower()}
        of = _email(account_id, thread_id, email_id, at) | {"direction": "sent" if sent else "received"}
        rows += [of | {"address": each} for each in people]
    await _write(session, rows)


async def note_meetings(session: AsyncSession, now: datetime) -> None:
    """
    The meetings of your calendars that ended, each with the guests who hadn't declined.

    One you declined isn't one. One moved, canceled or declined since is taken back while the copy still covers it.
    """
    await lock_people(session)
    zone, event = await zone_or_utc(session), CalendarEventRow
    query = (
        select(event, Connection.account_id, CalendarRow.external_id)
        .join(CalendarRow, CalendarRow.id == event.calendar_id)
        .join(Connection, Connection.id == CalendarRow.connection_id)
        # On a calendar shared with you, it is somebody else's meeting
        .where(CalendarRow.role == Role.OWNER, func.cardinality(event.guests) > 0)
        .where(event.reply.is_distinct_from(Reply.DECLINED), Connection.account_id.is_not(None))
        .where(or_(event.ends_at <= now, event.ends_on <= now.date() + _EDGE))
        .execution_options(populate_existing=True)
    )
    met: dict[tuple[str, str, datetime], dict[str, Any]] = {}
    for row, account_id, calendar_id in (await session.execute(query)).all():
        _, at = times_of(row, zone)
        of = {"channel": "meeting", "direction": "met", "account_id": account_id, "calendar_id": calendar_id}
        of |= {"event_id": row.external_id, "meeting": row.uid or row.external_id, "at": at}
        if at <= now:
            met |= {(each, of["meeting"], at): of | {"address": each} for each in row.guests}
    await _take_back(session, met)
    await _write(session, list(met.values()))


async def _take_back(session: AsyncSession, met: dict[tuple[str, str, datetime], dict[str, Any]]) -> None:
    contact = ContactMade
    query = (
        select(contact.id, contact.address, contact.meeting, contact.at)
        .join(Connection, Connection.account_id == contact.account_id)
        .join(
            CalendarRow,
            (CalendarRow.connection_id == Connection.id) & (CalendarRow.external_id == contact.calendar_id),
        )
        .join(CalendarSync, CalendarSync.calendar_id == CalendarRow.id)
        .where(contact.channel == "meeting", contact.at > CalendarSync.covers_from + _EDGE)
    )
    gone = [each for each, *key in await session.execute(query) if tuple(key) not in met]
    if gone:
        await session.execute(delete(contact).where(contact.id.in_(gone)))
