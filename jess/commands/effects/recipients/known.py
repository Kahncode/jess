"""
Each address against whom you know (tech §1.5). In the database alone: what is asked outside is in `asking`.

A name, whoever wrote it, only says whom to compare with, so it can make Jess ask you and never the reverse.
"""

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import Text, exists, func, literal, or_, select
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.effects.actions import Answering, Declared, Recipient
from jess.commands.effects.recipients.domains import domain_of, is_free_mailbox, mixes_scripts
from jess.commands.effects.recipients.findings import CheckedAddress, Found
from jess.commands.people.alike import Known, nearly
from jess.commands.people.from_mail import own_addresses
from jess.commands.people.views import Channel
from jess.db.contact_models import ContactMade
from jess.db.mail_models import EmailRow
from jess.db.people_models import ContactAddress, Organisation, Person
from shared.domains import registrable


@dataclass(frozen=True)
class Someone:
    """A person or a company you know, and an address said to be theirs, if there is one."""

    person_id: UUID | None
    person: str | None
    company_id: UUID | None
    company: str | None
    address: str | None = None
    # Someone else says so
    claimed: bool = False

    @property
    def is_company(self) -> bool:
        return self.person_id is None and self.company_id is not None


@dataclass(frozen=True)
class Met:
    """A recipient, as far as the database tells."""

    checked: CheckedAddress
    # You never confirmed it, so more is asked about it
    unknown: bool
    # Who it is for, for the model
    name: str | None


class _Book:
    def __init__(self, rows: Sequence[Someone], own: frozenset[str]) -> None:
        self.rows, self.own = rows, own
        self.confirmed = [each for each in rows if each.address and not each.claimed]
        self.near = Known({*own, *(each.address for each in self.confirmed if each.address)})

    def at(self, address: str) -> list[Someone]:
        return [each for each in self.rows if each.address == address]

    def named(self, name: str | None) -> list[Someone]:
        """The people and companies of this name. A first name alone is of everyone who has it."""
        said = (name or "").casefold().split()
        if not said:
            return []
        people = [(each, (each.person or "").casefold().split()) for each in self.rows]
        found = [each for each, theirs in people if theirs == said or (len(said) == 1 and theirs[:1] == said)]
        return found + [
            each for each in self.rows if each.is_company and (each.company or "").casefold().split() == said
        ]

    def theirs(self, meant: Iterable[Someone]) -> list[str]:
        """A company's are its own, not those of the people there."""
        ids = {each.person_id or each.company_id for each in meant}
        return sorted(
            {each.address for each in self.confirmed if (each.person_id or each.company_id) in ids and each.address}
        )

    def domain_of(self, company_id: UUID | None) -> str | None:
        """Where most of the addresses you know of a company are; None: only free mailboxes, or none."""
        of = [domain_of(each.address) for each in self.confirmed if each.address and each.company_id == company_id]
        counted = Counter(each for each in of if not is_free_mailbox(each))
        return min(counted, key=lambda each: (-counted[each], each), default=None) if company_id else None


async def met(session: AsyncSession, declared: Declared) -> list[Met]:
    """Each recipient, but your own addresses."""
    if not declared.recipients:
        return []
    own = await own_addresses(session)
    others = [each for each in declared.recipients if each.address not in own]
    book = _Book(await _people(session, others), own)
    return [await _meet(session, book, each, declared.answering) for each in others]


async def _meet(session: AsyncSession, book: _Book, recipient: Recipient, answering: Answering | None) -> Met:
    address = recipient.address
    rows, found = book.at(address), list[Found]()
    confirmed = [each for each in rows if not each.claimed]
    meant = book.named(recipient.name) or [each for each in rows if each.claimed]
    theirs = book.theirs(meant)
    is_theirs = any(_is_for(each, meant) for each in confirmed)
    like = None if confirmed else _like(book, address, theirs)
    if theirs and not is_theirs and like not in theirs:
        found.append(Found.OTHER_ADDRESS)
    if like is not None:
        found.append(Found.LOOKS_LIKE)
        if not meant and _same_name(like, address):
            meant = [each for each in book.confirmed if each.address == like]
            theirs = [] if like in book.own else [like]
    who = _who(meant or confirmed, theirs)
    company_domain = book.domain_of(who.company_id) if who else None
    sender = _written_by_another(address, answering)
    if sender is not None:
        found.append(Found.REPLY_ELSEWHERE)
    if not confirmed:
        found += _by_itself(domain_of(address), company_domain)
        found += [] if await _written_to(session, address) else [Found.FIRST_TIME]
    checked = CheckedAddress(
        address=address,
        person=who.person if who else None,
        company=who.company if who else None,
        company_domain=company_domain,
        usual=like if like in theirs else await _usual(session, theirs) if not is_theirs else None,
        like=like,
        sender=sender,
        found=tuple(found),
    )
    # A company's name is given as the company: no person is named
    named = None if who and who.is_company and who in book.named(recipient.name) else recipient.name
    return Met(checked, not confirmed, named or checked.person)


def _is_for(known: Someone, meant: Sequence[Someone]) -> bool:
    """An address of a person's company is one for them too, and so is one of a company's people for the company."""
    return any(
        known.person_id == each.person_id
        if known.person_id and each.person_id
        else known.company_id is not None and known.company_id == each.company_id
        for each in meant
    )


def _like(book: _Book, address: str, theirs: Sequence[str]) -> str | None:
    """Of the known ones it may be taken for: one of theirs first, then one with the same name before its domain."""
    near = book.near.near(address)
    return min(near, key=lambda each: (each not in theirs, not _same_name(each, address), each), default=None)


def _same_name(one: str, other: str) -> bool:
    return nearly(one.rpartition("@")[0], other.rpartition("@")[0])


def _who(people: Sequence[Someone], theirs: Sequence[str]) -> Someone | None:
    """Of several, one you have an address of."""
    return min(people, key=lambda each: each.address not in theirs, default=None)


def _written_by_another(address: str, answering: Answering | None) -> str | None:
    if answering is None or address != answering.reply_to:
        return None
    here, there = (domain_of(each) for each in (answering.sender, answering.reply_to))
    same = (registrable(here, private=True) or here) == (registrable(there, private=True) or there)
    return None if same else answering.sender


def _by_itself(domain: str, company_domain: str | None) -> list[Found]:
    said = {
        Found.FREE_MAILBOX: is_free_mailbox(domain) and company_domain is not None,
        Found.MIXED_SCRIPTS: mixes_scripts(domain),
    }
    return [each for each, is_so in said.items() if is_so]


async def _people(session: AsyncSession, recipients: Sequence[Recipient]) -> list[Someone]:
    """Everyone with an address, and the people and companies named here, who may have none."""
    row, company = ContactAddress, func.coalesce(ContactAddress.organisation_id, Person.organisation_id)
    query = (
        select(Person.id, Person.name, Organisation.id, Organisation.name, row.address, row.claimed_by)
        .select_from(row)
        .outerjoin(Person, Person.id == row.person_id)
        .outerjoin(Organisation, Organisation.id == company)
        .where(row.channel == Channel.EMAIL)
        .order_by(row.id)
    )
    found = [
        Someone(*each[:4], address=each[4].lower(), claimed=each[5] is not None)
        for each in await session.execute(query)
    ]
    names = {" ".join(each.name.casefold().split()) for each in recipients if each.name}
    if names:
        name = func.lower(Person.name)
        named = (
            select(Person.id, Person.name, Organisation.id, Organisation.name)
            .outerjoin(Organisation, Organisation.id == Person.organisation_id)
            .where(or_(name.in_(names), func.split_part(name, " ", 1).in_(names)))
            .order_by(Person.id)
        )
        found += [Someone(*each) for each in await session.execute(named)]
        companies = (
            select(Organisation.id, Organisation.name)
            .where(func.lower(Organisation.name).in_(names))
            .order_by(Organisation.id)
        )
        found += [Someone(None, None, *each) for each in await session.execute(companies)]
    return found


async def _written_to(session: AsyncSession, address: str) -> bool:
    to = EmailRow.to_addresses.concat(EmailRow.cc_addresses)
    by_mail = exists().where(EmailRow.sent, to.op("&&")(literal([address], ARRAY(Text))))
    before = exists().where(ContactMade.address == address, ContactMade.direction == "sent")
    return bool((await session.execute(select(or_(before, by_mail)))).scalar_one())


async def _usual(session: AsyncSession, theirs: Sequence[str]) -> str | None:
    """The one you use most."""
    if len(theirs) < 2:  # noqa: PLR2004 - nothing to choose
        return next(iter(theirs), None)
    used = ContactMade.address
    query = select(used).where(used.in_(theirs)).group_by(used).order_by(func.count().desc(), used).limit(1)
    return (await session.execute(query)).scalar_one_or_none() or theirs[0]
