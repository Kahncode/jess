"""
`/api/people` and `/api/companies`: who is around you, where and when they can be reached (features §16c), with undo.

Each is a page of the brain too: adding, renaming or deleting one here does it to their page. What is written here is
your word, so it is known; what someone else claims waits, `claimed_by` its source, until it is confirmed.
"""

from http import HTTPStatus
from typing import Any
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from jess.api.dependencies import Session
from jess.api.guard import unlogged
from jess.api.items import run
from jess.api.written import Written
from jess.commands.brain.pages import CreatePage, DeletePage, PageTitle, RenamePage
from jess.commands.brain.paths import PageKind
from jess.commands.people.addresses import AddAddress, ConfirmAddress, NewAddress, RemoveAddress
from jess.commands.people.companies import SetCompany
from jess.commands.people.hours import ConfirmPersonHours, RemovePersonHours, SetPersonHours
from jess.commands.people.views import (
    AddressView,
    CompanyView,
    PersonView,
    at_page,
    list_companies,
    list_people,
    page_of,
    read_company,
    read_person,
)
from jess.commands.scheduling.opening import NewOpening
from jess.db.people_models import Organisation, Person

router = APIRouter(tags=["people"])
_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.NOT_FOUND: {"description": "No such person, company, address or claim"},
    HTTPStatus.CONFLICT: {"description": "Refused: `error` says why, such as `page_exists` for a name that is taken"},
}


class Name(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: PageTitle


class Company(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Null: with no company
    company_id: UUID | None


class Claim(BaseModel):
    """The claim that was shown: a newer one isn't confirmed in its place."""

    model_config = ConfigDict(extra="forbid")
    claim_id: UUID


@router.get("/people")
async def get_people(session: Session) -> list[PersonView]:
    """Everyone, by name. Two people may have the same one."""
    return await list_people(session)


@router.post("/people", responses=_REFUSED)
@unlogged
async def add_person(session: Session, body: Name) -> Written[PersonView]:
    """With their page."""
    done = await run(session, CreatePage(kind=PageKind.PERSON, name=body.name))
    person_id = await at_page(session, Person, done.value.path)
    return done.showing(await read_person(session, person_id))


@router.get("/people/{person_id}", responses=_REFUSED)
async def get_person(session: Session, person_id: UUID) -> PersonView:
    return await read_person(session, person_id)


@router.put("/people/{person_id}/name", responses=_REFUSED)
@unlogged
async def rename_person(session: Session, person_id: UUID, body: Name) -> Written[PersonView]:
    """Their page's too, with the links to it. They keep their tasks, hours and addresses."""
    path = await page_of(session, Person, person_id)
    done = await run(session, RenamePage(path=path, name=body.name))
    return done.showing(await read_person(session, person_id))


@router.delete("/people/{person_id}", responses=_REFUSED)
async def delete_person(session: Session, person_id: UUID) -> Written[None]:
    """With their page, addresses and hours. Their tasks stay, without them."""
    return await run(session, DeletePage(path=await page_of(session, Person, person_id)))


@router.put("/people/{person_id}/company", responses=_REFUSED)
async def set_company(session: Session, person_id: UUID, body: Company) -> Written[PersonView]:
    return await run(session, SetCompany(person_id=person_id, company_id=body.company_id))


@router.put("/people/{person_id}/hours", responses=_REFUSED)
async def set_person_hours(session: Session, person_id: UUID, body: NewOpening) -> Written[PersonView]:
    """When they can be reached, in their time zone: for each task that needs to reach them."""
    return await run(session, SetPersonHours(person_id=person_id, opening=body))


@router.delete("/people/{person_id}/hours", responses=_REFUSED)
async def remove_person_hours(session: Session, person_id: UUID) -> Written[PersonView]:
    """They limit nothing again."""
    return await run(session, RemovePersonHours(person_id=person_id))


@router.post("/people/{person_id}/hours/confirm", responses=_REFUSED)
async def confirm_person_hours(session: Session, person_id: UUID, body: Claim) -> Written[PersonView]:
    """The claimed hours are right: they replace those there were. `claim_not_found` once there is a newer claim."""
    return await run(session, ConfirmPersonHours(person_id=person_id, claim_id=body.claim_id))


@router.delete("/people/{person_id}/hours/claim", responses=_REFUSED)
async def dismiss_person_hours(session: Session, person_id: UUID) -> Written[PersonView]:
    """The claimed hours are wrong: they are forgotten."""
    return await run(session, RemovePersonHours(person_id=person_id, claimed=True))


@router.post("/people/{person_id}/addresses", responses=_REFUSED)
@unlogged
async def add_person_address(session: Session, person_id: UUID, body: NewAddress) -> Written[AddressView]:
    return await run(session, AddAddress(person_id=person_id, new=body))


@router.get("/companies")
async def get_companies(session: Session) -> list[CompanyView]:
    return await list_companies(session)


@router.post("/companies", responses=_REFUSED)
@unlogged
async def add_company(session: Session, body: Name) -> Written[CompanyView]:
    """With its page."""
    done = await run(session, CreatePage(kind=PageKind.COMPANY, name=body.name))
    company_id = await at_page(session, Organisation, done.value.path)
    return done.showing(await read_company(session, company_id))


@router.get("/companies/{company_id}", responses=_REFUSED)
async def get_company(session: Session, company_id: UUID) -> CompanyView:
    return await read_company(session, company_id)


@router.put("/companies/{company_id}/name", responses=_REFUSED)
@unlogged
async def rename_company(session: Session, company_id: UUID, body: Name) -> Written[CompanyView]:
    path = await page_of(session, Organisation, company_id)
    done = await run(session, RenamePage(path=path, name=body.name))
    return done.showing(await read_company(session, company_id))


@router.delete("/companies/{company_id}", responses=_REFUSED)
async def delete_company(session: Session, company_id: UUID) -> Written[None]:
    """With its page and addresses. Its people stay, with no company."""
    return await run(session, DeletePage(path=await page_of(session, Organisation, company_id)))


@router.post("/companies/{company_id}/addresses", responses=_REFUSED)
@unlogged
async def add_company_address(session: Session, company_id: UUID, body: NewAddress) -> Written[AddressView]:
    return await run(session, AddAddress(company_id=company_id, new=body))


@router.post("/addresses/{address_id}/confirm", responses=_REFUSED)
async def confirm_address(session: Session, address_id: UUID) -> Written[AddressView]:
    """A claimed address is theirs: it is known from now on."""
    return await run(session, ConfirmAddress(address_id=address_id))


@router.delete("/addresses/{address_id}", responses=_REFUSED)
async def remove_address(session: Session, address_id: UUID) -> Written[None]:
    """A person's or a company's, known or claimed."""
    return await run(session, RemoveAddress(address_id=address_id))
