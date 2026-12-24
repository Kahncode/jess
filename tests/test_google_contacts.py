"""The Google adapter of the contacts: the contract of every contacts provider, on recorded answers."""

from collections.abc import Mapping
from typing import Any, override

import httpx2

from jess.providers.contacts import ContactsProvider
from jess.providers.google.contacts import GoogleContacts
from jess.providers.link import Answer
from tests.contacts_contract import ContactsContract, ContactsSituation
from tests.fake_google import PROJECT, answer

_RECORDED = {
    ContactsSituation.FOUND: "contacts_found",
    ContactsSituation.PERMISSION_MISSING: "permission_missing",
    ContactsSituation.API_SWITCHED_OFF: "api_switched_off",
    ContactsSituation.SIGN_IN_ENDED: "sign_in_refused",
    ContactsSituation.UNREACHABLE: "unavailable",
}


class _Recorded:
    """A link that answers from the recordings."""

    def __init__(self, situation: ContactsSituation) -> None:
        self.situation = situation

    async def get(self, address: str, parameters: Mapping[str, str]) -> Answer:
        assert address == "https://people.googleapis.com/v1/people:searchContacts"
        assert parameters["readMask"] == "names,emailAddresses,addresses"
        if self.situation is ContactsSituation.NOBODY:
            response = httpx2.Response(200, json={})
        elif self.situation is ContactsSituation.UNREADABLE:
            response = httpx2.Response(200, text="<html>Sign in to this network</html>")
        else:
            response = answer(_RECORDED[self.situation])
        return Answer(response.status_code, response.content)

    async def send(self, method: str, address: str, *_: Any, **__: Any) -> Answer:  # noqa: ANN401
        raise AssertionError(method, address)


class TestGoogleContacts(ContactsContract):
    @override
    def provider(self, situation: ContactsSituation) -> ContactsProvider:
        return GoogleContacts(_Recorded(situation), PROJECT)
