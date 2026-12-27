"""Whom a text is for, as code can tell, and your last emails to them, never to anyone else."""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import exists, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.people.from_mail import is_nobody
from jess.commands.people.views import Channel
from jess.commands.writing.picking import Place
from jess.db.people_models import ContactAddress, Person
from jess.providers.mail import Email, Headers, MailProvider

# How many of your emails a draft gets, how many are looked at for them, and the most of each
_MOST, _LOOKED_AT, _LENGTH = 5, 20, 1_500


@dataclass(frozen=True)
class Recipient:
    """Where a text goes. `address`: on that channel. `person_id`: for a channel whose address isn't known."""

    channel: Channel
    connection_id: UUID | None = None
    address: str | None = None
    person_id: UUID | None = None


@dataclass(frozen=True)
class Known:
    place: Place
    # Every address known to be theirs alone, in lower case, and the one written to
    addresses: frozenset[str]


async def who_is(session: AsyncSession, to: Recipient) -> Known:
    """
    The person or company whose address it is. An address someone only claims is theirs is nobody's.

    So is one that several people share: which of them reads it can't be told.
    """
    person_id, company_id, addresses = to.person_id, None, set[str]()
    if to.address is not None:
        addresses.add(to.address.lower())
        same = (ContactAddress.channel == to.channel) & (func.lower(ContactAddress.address) == to.address.lower())
        query = select(ContactAddress.person_id, ContactAddress.organisation_id)
        rows = (await session.execute(query.where(same, ContactAddress.claimed_by.is_(None)))).all()
        people = {row.person_id for row in rows if row.person_id}
        companies = {row.organisation_id for row in rows if row.organisation_id}
        person_id = people.pop() if len(people) == 1 else None
        company_id = companies.pop() if len(companies) == 1 else None
    if person_id is not None:
        theirs = select(Person.organisation_id).where(Person.id == person_id)
        company_id = (await session.execute(theirs)).scalar_one_or_none() or company_id
        other = aliased(ContactAddress)
        shared = exists().where(
            other.channel == ContactAddress.channel,
            func.lower(other.address) == func.lower(ContactAddress.address),
            other.claimed_by.is_(None),
            other.person_id.is_distinct_from(person_id),
        )
        query = select(func.lower(ContactAddress.address)).where(
            ContactAddress.person_id == person_id,
            ContactAddress.channel == Channel.EMAIL,
            ContactAddress.claimed_by.is_(None),
            ~shared,
        )
        addresses |= set((await session.execute(query)).scalars())
    return Known(Place(to.channel, to.connection_id, person_id, company_id), frozenset(addresses))


async def last_emails(mail: MailProvider, theirs: Collection[str], own: Collection[str]) -> list[str]:
    """What you wrote in your last emails to them alone, the newest first. `own`: yours. Raises a `ProviderError`."""
    found: dict[str, Headers] = {}
    # One that means something else in a search is never asked for
    for address in sorted(each for each in theirs if not is_nobody(each)):
        for each in await mail.search(f'in:sent to:"{address}"', _LOOKED_AT):
            found[each.ref.external_id] = each
    own = {*own, *(each.sender.address.lower() for each in found.values() if each.sent and each.sender)}
    texts: list[str] = []
    for each in sorted(found.values(), key=lambda one: one.at, reverse=True):
        if len(texts) == _MOST:
            break
        if is_to_them_alone(each, theirs, own) and (email := await mail.read_email(each.ref.external_id)):
            texts += [text[:_LENGTH] for text in [your_words(email)] if text]
    return texts


def is_to_them_alone(email: Headers, theirs: Collection[str], own: Collection[str]) -> bool:
    """Someone else in copy makes it an email to them too: it is left out. Yourself in copy doesn't."""
    others = {each.address.lower() for each in (*email.to, *email.cc)} - (set(own) - set(theirs))
    return email.sent and bool(others) and others <= set(theirs)


def your_words(email: Email) -> str:
    """Without what it quotes."""
    return "\n".join(each.text for each in email.text if each.yours).strip()


def spoken_to(emails: Sequence[Headers], own: Collection[str]) -> set[str]:
    """The names and addresses of everyone they were sent to."""
    everyone = [who for each in emails for who in (*each.to, *each.cc) if who.address.lower() not in own]
    return {text for who in everyone for text in (who.name, who.address.partition("@")[0])}
