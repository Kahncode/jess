"""The contacts of a Google account, from the People API."""

from pydantic import BaseModel, Field

from jess.providers.contacts import ADDRESS_LENGTH, CONTACT_NAME_LENGTH, Contact
from jess.providers.google.answers import read
from jess.providers.google.events import plain
from jess.providers.link import Link
from jess.providers.problems import Api
from shared.sign_in_contract import Permission

_CONTACTS = "https://people.googleapis.com/v1/people/me/connections"
_SEARCH = "https://people.googleapis.com/v1/people:searchContacts"
_FOUND_AT_MOST = "10"
_PAGE, _MAX_PAGES = "1000", 25
_NAMED = "nextPageToken,connections(resourceName,names(displayName),emailAddresses(value))"


class _Page(BaseModel):
    """Nothing of it is read: an answer that is one says enough."""


class _Name(BaseModel):
    display_name: str = Field(default="", alias="displayName")


class _Email(BaseModel):
    value: str = ""


class _Address(BaseModel):
    formatted_value: str = Field(default="", alias="formattedValue")


class _Person(BaseModel):
    resource_name: str = Field(alias="resourceName", min_length=1)
    names: list[_Name] = []
    email_addresses: list[_Email] = Field(default=[], alias="emailAddresses")
    addresses: list[_Address] = []


class _Everyone(BaseModel):
    connections: list[_Person] = []
    next_page_token: str | None = Field(default=None, alias="nextPageToken")


class _Result(BaseModel):
    person: _Person


class _Results(BaseModel):
    results: list[_Result] = []


class GoogleContacts:
    def __init__(self, link: Link, project: str) -> None:
        self._link = link
        self._project = project

    async def try_reading(self) -> None:
        answer = await self._link.get(_CONTACTS, {"personFields": "names", "pageSize": "1"})
        read(answer, _Page, api=Api.CONTACTS, needs=Permission.CONTACTS_READ, project=self._project)

    async def everyone(self) -> tuple[Contact, ...]:
        asked = {"personFields": "names,emailAddresses", "pageSize": _PAGE, "fields": _NAMED}
        found: list[Contact] = []
        for _ in range(_MAX_PAGES):
            answer = await self._link.get(_CONTACTS, asked)
            page = read(answer, _Everyone, api=Api.CONTACTS, needs=Permission.CONTACTS_READ, project=self._project)
            found += [_contact(person) for person in page.connections]
            if page.next_page_token is None:
                break
            asked["pageToken"] = page.next_page_token
        return tuple(each for each in found if each.emails)

    async def find(self, name: str) -> tuple[Contact, ...]:
        # An empty query is how Google is told to load the contacts it then searches
        asked = {"query": name.strip(), "readMask": "names,emailAddresses,addresses", "pageSize": _FOUND_AT_MOST}
        answer = await self._link.get(_SEARCH, asked)
        found = read(answer, _Results, api=Api.CONTACTS, needs=Permission.CONTACTS_READ, project=self._project)
        contacts = (_contact(result.person) for result in found.results)
        return tuple(each for each in contacts if each.name) if asked["query"] else ()


def _contact(person: _Person) -> Contact:
    return Contact(
        external_id=person.resource_name,
        name=next(filter(None, (one_line(each.display_name, CONTACT_NAME_LENGTH) for each in person.names)), ""),
        emails=tuple(filter(None, (one_line(each.value, 320) for each in person.email_addresses))),
        addresses=tuple(filter(None, (one_line(each.formatted_value, ADDRESS_LENGTH) for each in person.addresses))),
    )


def one_line(text: str, length: int) -> str:
    """Google writes an address on several lines."""
    lines = (line.strip(" \t,") for line in plain(text, length).splitlines())
    return ", ".join(line for line in lines if line)[:length].strip()
