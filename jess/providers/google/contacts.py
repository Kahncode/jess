"""The contacts of a Google account, from the People API."""

from pydantic import BaseModel

from jess.providers.google.answers import read
from jess.providers.link import Link
from jess.providers.problems import Api
from shared.sign_in_contract import Permission

_CONTACTS = "https://people.googleapis.com/v1/people/me/connections"


class _Page(BaseModel):
    """Nothing of it is read: an answer that is one says enough."""


class GoogleContacts:
    def __init__(self, link: Link, project: str) -> None:
        self._link = link
        self._project = project

    async def try_reading(self) -> None:
        answer = await self._link.get(_CONTACTS, {"personFields": "names", "pageSize": "1"})
        read(answer, _Page, api=Api.CONTACTS, needs=Permission.CONTACTS_READ, project=self._project)
