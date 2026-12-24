"""The Google adapter: the contract of every calendar provider, on recorded answers, and what is Google's own."""

from collections.abc import Mapping
from typing import Any, override

import httpx2

from jess.providers.calendars import CalendarProvider
from jess.providers.google.calendars import GoogleCalendars
from jess.providers.link import Answer
from tests.calendar_contract import PROJECT, CalendarContract, Situation
from tests.fake_google import CALENDAR_LIST, answer, calendar_page

EVENTS = "https://www.googleapis.com/calendar/v3/calendars/alex.example%40gmail.com/events"
_RECORDED = {
    Situation.PERMISSION_MISSING: "permission_missing",
    Situation.API_SWITCHED_OFF: "api_switched_off",
    Situation.SIGN_IN_ENDED: "sign_in_refused",
    Situation.RATE_LIMITED: "rate_limited",
    Situation.REFUSED_BY_ORGANIZATION: "refused_by_organization",
    Situation.UNREACHABLE: "unavailable",
    Situation.CALENDAR_CLOSED: "calendar_not_found",
}


class _Recorded:
    """A link that answers from the recordings."""

    def __init__(self, situation: Situation) -> None:
        self.situation = situation

    async def get(self, address: str, parameters: Mapping[str, str]) -> Answer:
        # The calendar's id is one segment of the address, its `@` encoded
        assert address in {CALENDAR_LIST, EVENTS}
        response = self._response(address, parameters)
        return Answer(response.status_code, response.content)

    async def send(self, method: str, address: str, *_: Any, **__: Any) -> Answer:  # noqa: ANN401
        raise AssertionError(method, address)

    def _response(self, address: str, parameters: Mapping[str, str]) -> httpx2.Response:
        if self.situation is Situation.UNREADABLE:
            return httpx2.Response(200, text="<html>Sign in to this network</html>")
        if self.situation in _RECORDED:
            return answer(_RECORDED[self.situation])
        if self.situation is Situation.CUT_SHORT and parameters.get("pageToken"):
            return answer("unavailable")
        if address == CALENDAR_LIST:
            return calendar_page(parameters)
        if token := parameters.get("syncToken"):
            # Google refuses a period beside a token
            assert not {"timeMin", "timeMax"} & set(parameters)
            return answer("events_changes" if token == "sync-1" else "sync_token_too_old")  # noqa: S105
        assert (parameters["timeMin"], parameters["timeMax"]) == ("2026-12-01T00:00:00Z", "2027-12-01T00:00:00Z")
        return answer("events_page_2" if parameters.get("pageToken") else "events_page_1")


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
