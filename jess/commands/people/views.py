"""A person and a company, as the app shows them: what is known apart from what is only claimed."""

from collections import defaultdict
from collections.abc import Collection
from datetime import date, datetime
from enum import StrEnum
from typing import Annotated, Any
from uuid import UUID

from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.known import one_line
from jess.commands.layer import Actor, NotFoundError, execute
from jess.commands.scheduling.hours import Hours, read_hours
from jess.commands.scheduling.parts import NamedPerson
from jess.db.brain_models import BrainPage
from jess.db.contact_models import ContactMade
from jess.db.people_models import ContactAddress, ItemPerson, Organisation, Person
from jess.db.scheduling_models import OpeningHours


class Channel(StrEnum):
    EMAIL = "email"
    PHONE = "phone"
    SLACK = "slack"
    WHATSAPP = "whatsapp"
    LINKEDIN = "linkedin"


# "an email from Marta": who or what claims something of them
Source = Annotated[str, Field(max_length=300), AfterValidator(one_line), Field(min_length=1)]


class NamedCompany(BaseModel):
    id: UUID
    name: str


class AddressView(BaseModel):
    id: UUID
    channel: Channel
    address: str
    # Who or what says so. Null: it is known, as you confirmed it or wrote to it
    claimed_by: str | None
    # Known only because you wrote to it: you never confirmed it
    by_mail: bool = False
    # The day you confirmed it, or its source claimed it. Null: known only by mail, or nobody noted it
    said_on: date | None = None


class PersonHours(BaseModel):
    """When a person can be reached, in their time zone."""

    time_zone: str
    hours: Hours


class ClaimedHours(PersonHours):
    """Hours someone else says are theirs: they count for nothing until you confirm them, by this id."""

    id: UUID
    claimed_by: str


class InTouch(BaseModel):
    """The rhythm you chose for a person, counted from the last contact."""

    every_days: int
    # The day a follow-up comes, if nothing happens before. Past: it is there
    next_on: date
    # The follow-up that is open now
    item_id: UUID | None


class PersonView(BaseModel):
    id: UUID
    name: str
    # Their page in the brain, null until there is something to say about them
    page: str | None
    company: NamedCompany | None
    addresses: list[AddressView]
    # Null: nobody said, so they limit nothing
    hours: PersonHours | None
    # The day you gave or confirmed them
    hours_said_on: date | None
    claimed_hours: ClaimedHours | None
    # The latest email or meeting with an address you know is theirs. Null: none that Jess knows of
    last_contact: datetime | None
    keep_in_touch: InTouch | None


class CompanyView(BaseModel):
    id: UUID
    name: str
    page: str
    addresses: list[AddressView]
    people: list[NamedPerson]


class PersonNotFoundError(NotFoundError):
    code = "person_not_found"

    def __init__(self) -> None:
        super().__init__("No such person")


class CompanyNotFoundError(NotFoundError):
    code = "company_not_found"

    def __init__(self) -> None:
        super().__init__("No such company")


async def get_person(session: AsyncSession, person_id: UUID, *, alone: bool = False) -> Person:
    """
    Held until the transaction ends, so they aren't deleted while something is written of them.

    `alone`: no other command holds them so meanwhile, for one that looks for a row of theirs, then adds it.
    """
    query = select(Person).where(Person.id == person_id).with_for_update(read=not alone, key_share=True)
    found = (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()
    if found is None:
        raise PersonNotFoundError
    return found


async def get_company(session: AsyncSession, company_id: UUID, *, alone: bool = False) -> Organisation:
    """Held, as a person is."""
    query = select(Organisation).where(Organisation.id == company_id).with_for_update(read=not alone, key_share=True)
    found = (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()
    if found is None:
        raise CompanyNotFoundError
    return found


async def _addresses(session: AsyncSession, column: Any, ids: Collection[UUID]) -> dict[UUID, list[AddressView]]:  # noqa: ANN401
    found: dict[UUID, list[AddressView]] = defaultdict(list)
    query = select(column, ContactAddress).where(column.in_(ids)).order_by(ContactAddress.id)
    for of, row in (await session.execute(query.execution_options(populate_existing=True))).all():
        found[of].append(AddressView.model_validate(row, from_attributes=True))
    return found


async def last_contacts(session: AsyncSession, person_ids: Collection[UUID] | None = None) -> dict[UUID, datetime]:
    """Worked out from the contacts at each one's known addresses. A claimed one counts for nobody."""
    address = ContactAddress
    query = (
        select(address.person_id, func.max(ContactMade.at))
        .join(ContactMade, ContactMade.address == func.lower(address.address))
        .where(address.person_id.is_not(None), address.channel == Channel.EMAIL, address.claimed_by.is_(None))
        .group_by(address.person_id)
    )
    if person_ids is not None:
        query = query.where(address.person_id.in_(person_ids))
    return {person_id: at for person_id, at in (await session.execute(query)).all() if person_id}


async def read_rhythms(session: AsyncSession, person_ids: Collection[UUID] | None = None) -> dict[UUID, InTouch]:
    from jess.commands.people.in_touch import read_rows  # noqa: PLC0415 - it uses these views

    rows = await read_rows(session, person_ids)
    return {
        each.person_id: InTouch(
            every_days=each.every_days, next_on=each.next_on, item_id=each.item_id if each.is_open else None
        )
        for each in rows
    }


async def list_people(session: AsyncSession, person_ids: Collection[UUID] | None = None) -> list[PersonView]:
    """Those people, or everyone, by name."""
    query = (
        select(Person.id, Person.name, BrainPage.path, Organisation.id.label("company_id"), Organisation.name)
        .outerjoin(BrainPage, BrainPage.id == Person.page_id)
        .outerjoin(Organisation, Organisation.id == Person.organisation_id)
        .order_by(func.lower(Person.name), Person.id)
    )
    if person_ids is not None:
        query = query.where(Person.id.in_(person_ids))
    rows = (await session.execute(query)).all()
    ids = [row[0] for row in rows]
    addresses = await _addresses(session, ContactAddress.person_id, ids)
    contacts, rhythms = await last_contacts(session, person_ids), await read_rhythms(session, person_ids)
    known, said_on, claimed = await _hours(session)
    return [
        PersonView(
            id=person_id,
            name=name,
            page=page,
            company=None if company_id is None else NamedCompany(id=company_id, name=company),
            addresses=addresses.get(person_id, []),
            hours=known.get(person_id),
            hours_said_on=said_on.get(person_id),
            claimed_hours=claimed.get(person_id),
            last_contact=contacts.get(person_id),
            keep_in_touch=rhythms.get(person_id),
        )
        for person_id, name, page, company_id, company in rows
    ]


async def _hours(
    session: AsyncSession,
) -> tuple[dict[UUID, PersonHours], dict[UUID, date | None], dict[UUID, ClaimedHours]]:
    """Those that count, the day you said so, and those someone claims."""
    hours = await read_hours(session, "opening_hours_id")
    row = OpeningHours
    query = select(row.id, row.person_id, row.time_zone, row.claimed_by, row.said_on).where(row.person_id.is_not(None))
    known, said_on, claimed = {}, {}, {}
    for opening_id, person_id, zone, claimed_by, on in await session.execute(query):
        if claimed_by is None:
            known[person_id] = PersonHours(time_zone=zone, hours=hours[opening_id])
            said_on[person_id] = on
        else:
            said = {"time_zone": zone, "hours": hours[opening_id], "claimed_by": claimed_by}
            claimed[person_id] = ClaimedHours(id=opening_id, **said)
    return known, said_on, claimed


async def read_person(session: AsyncSession, person_id: UUID) -> PersonView:
    if not (found := await list_people(session, [person_id])):
        raise PersonNotFoundError
    return found[0]


async def list_companies(session: AsyncSession, company_ids: Collection[UUID] | None = None) -> list[CompanyView]:
    query = (
        select(Organisation.id, Organisation.name, BrainPage.path)
        .join(BrainPage, BrainPage.id == Organisation.page_id)
        .order_by(func.lower(Organisation.name), Organisation.id)
    )
    if company_ids is not None:
        query = query.where(Organisation.id.in_(company_ids))
    rows = (await session.execute(query)).all()
    ids = [row.id for row in rows]
    addresses = await _addresses(session, ContactAddress.organisation_id, ids)
    people: dict[UUID, list[NamedPerson]] = defaultdict(list)
    named = select(Person.organisation_id, Person.id, Person.name).where(Person.organisation_id.in_(ids))
    for company_id, person_id, name in await session.execute(named.order_by(func.lower(Person.name), Person.id)):
        if company_id is not None:
            people[company_id].append(NamedPerson(id=person_id, name=name))
    return [
        CompanyView(
            id=row.id,
            name=row.name,
            page=row.path,
            addresses=addresses.get(row.id, []),
            people=people.get(row.id, []),
        )
        for row in rows
    ]


async def read_company(session: AsyncSession, company_id: UUID) -> CompanyView:
    if not (found := await list_companies(session, [company_id])):
        raise CompanyNotFoundError
    return found[0]


async def at_page(session: AsyncSession, table: type[Person | Organisation], path: str) -> UUID:
    """Who the page is about: every page of that kind has its row."""
    query = select(table.id).join(BrainPage, BrainPage.id == table.page_id).where(BrainPage.path == path)
    return (await session.execute(query)).scalar_one()


async def page_of_company(session: AsyncSession, company_id: UUID) -> str:
    query = select(BrainPage.path).join(Organisation, BrainPage.id == Organisation.page_id)
    if (path := (await session.execute(query.where(Organisation.id == company_id))).scalar_one_or_none()) is None:
        raise CompanyNotFoundError
    return path


async def page_of_person(session: AsyncSession, person_id: UUID) -> str | None:
    """None: they have none yet."""
    query = select(BrainPage.path).select_from(Person).outerjoin(BrainPage, BrainPage.id == Person.page_id)
    if (row := (await session.execute(query.where(Person.id == person_id))).one_or_none()) is None:
        raise PersonNotFoundError
    return row[0]


def with_people(item_ids: Collection[UUID]) -> Select[UUID, UUID, str]:
    """Who each item is with: the item, the person and their name, in the order they were added."""
    query = select(ItemPerson.item_id, Person.id, Person.name).join(Person, Person.id == ItemPerson.person_id)
    return query.where(ItemPerson.item_id.in_(item_ids)).order_by(ItemPerson.id)


async def example_person(session: AsyncSession, *, company: bool = False) -> UUID:
    """A person, or a company, for a command's example, by the page that makes them."""
    from jess.commands.brain.pages import CreatePage  # noqa: PLC0415 - only the examples need a page
    from jess.commands.brain.paths import PageKind  # noqa: PLC0415

    page = await CreatePage.example(session)
    page = page.model_copy(update={"kind": PageKind.COMPANY if company else PageKind.PERSON})
    path = (await execute(session, page, actor=Actor.YOU)).value.path
    return await at_page(session, Organisation if company else Person, path)
