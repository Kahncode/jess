"""A person's history (features §16c), and how long they usually take to answer: worked out by code from the dates alone."""

from collections.abc import Iterable
from datetime import datetime, timedelta
from enum import StrEnum
from statistics import median
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.people.views import get_person
from jess.db.calendar_models import CalendarEventRow
from jess.db.connection_models import CalendarRow, Connection
from jess.db.contact_models import ContactMade
from jess.db.mail_models import EmailRow
from jess.db.people_models import ContactAddress
from jess.providers.registry import event_page, thread_page
from shared.sign_in_contract import Provider

# Fewer answers than this tell nothing usual, and older ones than the last of these say little of now
_FEWEST, _LATEST = 3, 20
MOST_LISTED = 200


class ContactChannel(StrEnum):
    EMAIL = "email"
    MEETING = "meeting"


class Direction(StrEnum):
    SENT = "sent"
    RECEIVED = "received"
    MET = "met"


class ContactView(BaseModel):
    """An email, by its thread, or a meeting, by its event: the provider's ids."""

    id: UUID
    channel: ContactChannel
    direction: Direction
    at: datetime
    address: str
    # The account it was through, null once that was removed
    connection_id: UUID | None
    thread_id: str | None
    email_id: str | None
    calendar_id: str | None
    event_id: str | None
    # The email's subject, or the meeting's name, while Jess has it. Someone else's words: only ever text
    title: str | None
    # Its page at the provider, None when there is none now
    link: str | None


# The rest is of its account
_KEPT = ContactView.model_fields.keys() - {"connection_id", "title", "link"}


class PersonHistory(BaseModel):
    last_contact: datetime | None
    # In minutes: the middle one of their last answers. Null: too few to say
    usually_answers_in_min: int | None
    # The newest first
    contacts: list[ContactView]


def _of(person_id: UUID) -> Select[ContactMade]:
    """At the addresses you know are theirs."""
    theirs = select(func.lower(ContactAddress.address)).where(
        ContactAddress.person_id == person_id, ContactAddress.channel == "email", ContactAddress.claimed_by.is_(None)
    )
    return select(ContactMade).where(ContactMade.address.in_(theirs))


def usual_wait(emails: Iterable[tuple[str, datetime, str]]) -> timedelta | None:
    """
    From your first email they hadn't answered yet to their answer in its thread: the median of the last ones.

    `emails`: the thread, when, and which way, in any order. An email of theirs that answers nothing isn't counted.
    """
    asked: dict[str, datetime] = {}
    waits: list[float] = []
    for thread, at, direction in sorted(emails, key=lambda each: each[1]):
        if direction == Direction.SENT:
            asked.setdefault(thread, at)
        elif (since := asked.pop(thread, None)) is not None:
            waits.append((at - since).total_seconds())
    return timedelta(seconds=median(waits[-_LATEST:])) if len(waits) >= _FEWEST else None


async def usually_answers_in(session: AsyncSession, person_id: UUID) -> timedelta | None:
    """None: Jess doesn't know yet."""
    query = _of(person_id).where(ContactMade.channel == ContactChannel.EMAIL)
    columns = ContactMade.account_id, ContactMade.thread_id, ContactMade.at, ContactMade.direction
    rows = (await session.execute(query.with_only_columns(*columns))).all()
    return usual_wait((f"{account}/{thread}", at, direction) for account, thread, at, direction in rows)


def _view(contact: ContactMade, account: Connection | None, title: str | None, event_link: str | None) -> ContactView:
    link = None
    if account is not None and contact.thread_id is not None:
        link = thread_page(Provider(account.provider), contact.thread_id, account.name)
    elif account is not None and event_link is not None:
        link = event_page(Provider(account.provider), event_link, account.name)
    kept = {name: getattr(contact, name) for name in _KEPT}
    return ContactView(**kept, connection_id=account.id if account else None, title=title or None, link=link)


async def read_history(
    session: AsyncSession, person_id: UUID, *, before: datetime | None = None, limit: int = 50
) -> PersonHistory:
    await get_person(session, person_id)
    query = _of(person_id).add_columns(Connection, EmailRow.subject, CalendarEventRow.title, CalendarEventRow.link)
    query = (
        query.outerjoin(Connection, Connection.account_id == ContactMade.account_id)
        .outerjoin(EmailRow, (EmailRow.connection_id == Connection.id) & (EmailRow.external_id == ContactMade.email_id))
        .outerjoin(
            CalendarRow,
            (CalendarRow.connection_id == Connection.id) & (CalendarRow.external_id == ContactMade.calendar_id),
        )
        .outerjoin(
            CalendarEventRow,
            (CalendarEventRow.calendar_id == CalendarRow.id) & (CalendarEventRow.external_id == ContactMade.event_id),
        )
    )
    if before is not None:
        query = query.where(ContactMade.at < before)
    rows = (await session.execute(query.order_by(ContactMade.at.desc(), ContactMade.id).limit(limit))).all()
    last = _of(person_id).with_only_columns(func.max(ContactMade.at))
    wait = await usually_answers_in(session, person_id)
    return PersonHistory(
        last_contact=(await session.execute(last)).scalar_one(),
        usually_answers_in_min=None if wait is None else round(wait.total_seconds() / 60),
        contacts=[
            _view(contact, connection, subject or event_title, event_link)
            for contact, connection, subject, event_title, event_link in rows
        ],
    )
