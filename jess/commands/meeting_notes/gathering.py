"""What Jess knows of the people of a meeting, found by code: who they are, your last contact, what is open, your emails."""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import Text, any_, func, literal, or_, select
from sqlalchemy.dialects.postgresql import ARRAY, distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.injection.origins import outside_items
from jess.commands.items.common import OPEN_STATUSES
from jess.commands.meeting_notes.choosing import others_at
from jess.commands.meeting_notes.views import LastContact, NotePerson
from jess.commands.people.views import Channel
from jess.db.calendar_models import CalendarEventRow
from jess.db.connection_models import CalendarRow, Connection
from jess.db.contact_models import ContactMade
from jess.db.mail_models import EmailRow
from jess.db.models import Item, ItemPerson
from jess.db.people_models import ContactAddress, Person
from jess.providers.registry import event_page, thread_page
from shared.sign_in_contract import Permission, Provider

_MOST_PEOPLE, _MOST_ITEMS, _MOST_THREADS = 20, 20, 5
# An older email says little of what is open now
_EMAILS_BACK = timedelta(days=60)


@dataclass(frozen=True)
class OpenItem:
    id: UUID
    title: str
    due: str | None
    outside: bool


@dataclass(frozen=True)
class RecentEmail:
    """The latest of a thread with them."""

    row: EmailRow
    link: str | None


@dataclass(frozen=True)
class Known:
    people: tuple[NotePerson, ...]
    more_people: int
    items: tuple[OpenItem, ...]
    emails: tuple[RecentEmail, ...]


async def gather(session: AsyncSession, event: CalendarEventRow, yours: frozenset[str], now: datetime) -> Known:
    there = others_at(event, yours)
    shown = there[:_MOST_PEOPLE]
    persons = await _persons(session, shown)
    addresses = {each: await _addresses(session, each, persons.get(each)) for each in shown}
    people = [
        NotePerson(
            address=each,
            name=persons[each].name if each in persons else None,
            person_id=persons[each].id if each in persons else None,
            last_contact=await _last_contact(session, addresses[each], now),
        )
        for each in shown
    ]
    every = {one for some in addresses.values() for one in some}
    return Known(
        people=tuple(people),
        more_people=len(there) - len(shown),
        items=await _items(session, {each.id for each in persons.values()}),
        emails=await _emails(session, every, now),
    )


async def _persons(session: AsyncSession, addresses: Collection[str]) -> dict[str, Person]:
    """Whose address each is, as you know it: a claimed one is nobody's."""
    address = func.lower(ContactAddress.address)
    query = (
        select(address, Person)
        .join(Person, Person.id == ContactAddress.person_id)
        .where(ContactAddress.channel == Channel.EMAIL, ContactAddress.claimed_by.is_(None))
        .where(address.in_(addresses))
        .order_by(ContactAddress.id.desc())
    )
    return {row[0]: row[1] for row in (await session.execute(query)).all()}


async def _addresses(session: AsyncSession, address: str, person: Person | None) -> set[str]:
    """The one invited, and the others you know are theirs."""
    if person is None:
        return {address}
    query = select(func.lower(ContactAddress.address)).where(
        ContactAddress.person_id == person.id,
        ContactAddress.channel == Channel.EMAIL,
        ContactAddress.claimed_by.is_(None),
    )
    return {address, *(await session.execute(query)).scalars()}


async def _last_contact(session: AsyncSession, addresses: Collection[str], now: datetime) -> LastContact | None:
    query = (
        select(ContactMade, Connection.provider, Connection.name)
        .outerjoin(Connection, Connection.account_id == ContactMade.account_id)
        .where(ContactMade.address.in_(addresses), ContactMade.at <= now)
        .order_by(ContactMade.at.desc(), ContactMade.id)
        .limit(1)
    )
    if (found := (await session.execute(query)).first()) is None:
        return None
    contact, provider, account = found
    if contact.channel == "email":
        link = (
            None
            if provider is None or contact.thread_id is None
            else thread_page(Provider(provider), contact.thread_id, account)
        )
        return LastContact(channel="email", at=contact.at, link=link)
    of_event = (
        select(CalendarEventRow.link)
        .join(CalendarRow, CalendarRow.id == CalendarEventRow.calendar_id)
        .where(CalendarRow.external_id == contact.calendar_id, CalendarEventRow.external_id == contact.event_id)
        .where(CalendarEventRow.link.is_not(None))
    )
    link = None if provider is None else (await session.execute(of_event.limit(1))).scalar_one_or_none()
    return LastContact(
        channel="meeting", at=contact.at, link=event_page(Provider(provider), link, account) if link else None
    )


async def _items(session: AsyncSession, person_ids: Collection[UUID]) -> tuple[OpenItem, ...]:
    """What you have open with them, what is due first."""
    with_them = select(ItemPerson.item_id).where(ItemPerson.person_id.in_(person_ids))
    query = (
        select(Item.id, Item.title, Item.due)
        .where(Item.id.in_(with_them), Item.status.in_(OPEN_STATUSES))
        .order_by(Item.due.nulls_last(), Item.id)
        .limit(_MOST_ITEMS)
    )
    rows = (await session.execute(query)).all()
    outside = await outside_items(session, {row.id for row in rows})
    return tuple(
        OpenItem(row.id, row.title, row.due.isoformat() if row.due else None, row.id in outside) for row in rows
    )


async def _emails(session: AsyncSession, addresses: Collection[str], now: datetime) -> tuple[RecentEmail, ...]:
    """The latest of each thread, written by one of them or by you to one of them."""
    email, theirs = EmailRow, literal(sorted(addresses), ARRAY(Text))
    # Addresses are kept as they were written
    to = func.lower(func.array_to_string(email.to_addresses.concat(email.cc_addresses), " "))
    latest = (
        select(email.id)
        .join(Connection, Connection.id == email.connection_id)
        .where(Connection.mail, Connection.granted.contains([Permission.MAIL_READ.value]))
        .where(~email.automatic, email.at > now - _EMAILS_BACK, email.at <= now)
        .where(
            or_(
                ~email.sent & (func.lower(email.sender) == any_(theirs)),
                email.sent & func.string_to_array(to, " ").op("&&")(theirs),
            )
        )
        .ext(distinct_on(email.connection_id, email.thread_id))
        .order_by(email.connection_id, email.thread_id, email.at.desc(), email.id)
    )
    query = (
        select(email, Connection.provider, Connection.name)
        .join(Connection, Connection.id == email.connection_id)
        .where(email.id.in_(latest))
        .order_by(email.at.desc(), email.id)
        .limit(_MOST_THREADS)
    )
    rows = (await session.execute(query)).all()
    return tuple(RecentEmail(row, thread_page(Provider(provider), row.thread_id, name)) for row, provider, name in rows)
