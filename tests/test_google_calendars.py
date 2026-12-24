"""The Google adapter: the contract of every calendar provider, on recorded answers, and what is Google's own."""

from collections.abc import Mapping
from typing import override

import httpx2

from jess.providers.calendars import CalendarProvider
from jess.providers.google.calendars import GoogleCalendars
from jess.providers.link import Answer
from tests.calendar_contract import PROJECT, CalendarContract, Situation
from tests.fake_google import CALENDAR_LIST, answer, calendar_page

_RECORDED = {
    Situation.PERMISSION_MISSING: "permission_missing",
    Situation.API_SWITCHED_OFF: "api_switched_off",
    Situation.SIGN_IN_ENDED: "sign_in_refused",
    Situation.RATE_LIMITED: "rate_limited",
    Situation.REFUSED_BY_ORGANIZATION: "refused_by_organization",
    Situation.UNREACHABLE: "unavailable",
}


class _Recorded:
    """A link that answers from the recordings."""

    def __init__(self, situation: Situation) -> None:
        self.situation = situation

    async def get(self, address: str, parameters: Mapping[str, str]) -> Answer:
        assert address == CALENDAR_LIST
        response = self._response(parameters)
        return Answer(response.status_code, response.content)

    def _response(self, parameters: Mapping[str, str]) -> httpx2.Response:
        if self.situation is Situation.UNREADABLE:
            return httpx2.Response(200, text="<html>Sign in to this network</html>")
        if self.situation in _RECORDED:
            return answer(_RECORDED[self.situation])
        if self.situation is Situation.CUT_SHORT and parameters.get("pageToken"):
            return answer("unavailable")
        return calendar_page(parameters)


class TestGoogleCalendars(CalendarContract):
    @override
    def provider(self, situation: Situation) -> CalendarProvider:
        return GoogleCalendars(_Recorded(situation), PROJECT)

    async def test_the_name_and_color_are_those_of_your_own_list(self) -> None:
        read = await self.provider(Situation.CALENDARS).list_calendars()

        assert read.address == "alex.example@gmail.com"
        assert [(each.name, each.color) for each in read.calendars[:2]] == [
            ("Personal", "#0b8043"),
            ("Family", "#8e24aa"),
        ]
