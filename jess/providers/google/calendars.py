"""The calendars of a Google account, from the Calendar API's calendar list, and their events, read and written."""

import re
from typing import Literal

from pydantic import BaseModel, Field

from jess.providers.calendars import NAME_LENGTH, AccountCalendars, Calendar, Role
from jess.providers.events import Period, ReadEvents
from jess.providers.google.answers import read
from jess.providers.google.events import Events
from jess.providers.google.writing import Writing
from jess.providers.link import Link
from jess.providers.problems import Api, UnreachableError
from shared.calendar_contract import instance_in
from shared.core.logging import get_logger
from shared.sign_in_contract import Permission

_LIST = "https://www.googleapis.com/calendar/v3/users/me/calendarList"
_PAGE = "250"
# Far more calendars than an account has: a list that never ends is no answer
_MAX_PAGES = 40
_ROLES = {
    "owner": Role.OWNER,
    "writer": Role.WRITER,
    "reader": Role.READER,
    "freeBusyReader": Role.FREE_BUSY,
}
_COLOR = re.compile(r"#[0-9a-f]{6}")


class _Entry(BaseModel):
    id: str = Field(min_length=1)
    summary: str = ""
    # The name you gave it in your own list
    summary_override: str = Field(default="", alias="summaryOverride")
    description: str = ""
    background_color: str = Field(default="", alias="backgroundColor")
    access_role: Literal["owner", "writer", "reader", "freeBusyReader"] = Field(alias="accessRole")
    primary: bool = False


class _Page(BaseModel):
    items: list[_Entry] = []
    next_page_token: str | None = Field(default=None, alias="nextPageToken")


class GoogleCalendars(Writing):
    def __init__(self, link: Link, project: str) -> None:
        super().__init__(link, project)
        self._events = Events(link, project)

    async def read_events(self, calendar_id: str, period: Period) -> ReadEvents:
        return await self._events.whole(calendar_id, period)

    async def read_changes(self, calendar_id: str, token: str) -> ReadEvents:
        return await self._events.changes(calendar_id, token)

    async def list_calendars(self) -> AccountCalendars:
        entries: list[_Entry] = []
        # Hidden in Google's own list, they still make you busy
        parameters = {"maxResults": _PAGE, "showHidden": "true"}
        for _ in range(_MAX_PAGES):
            answer = await self._link.get(_LIST, parameters)
            page = read(answer, _Page, api=Api.CALENDARS, needs=Permission.CALENDARS_LIST, project=self._project)
            entries += page.items
            if page.next_page_token is None:
                # The main calendar's id is the account's address
                address = next((entry.id for entry in entries if entry.primary), None)
                return AccountCalendars(address=address, calendars=tuple(_calendar(entry) for entry in entries))
            parameters["pageToken"] = page.next_page_token
        get_logger().warning("Google's list of calendars doesn't end", pages=_MAX_PAGES)
        raise UnreachableError


def _calendar(entry: _Entry) -> Calendar:
    color = entry.background_color.lower()
    return Calendar(
        external_id=entry.id,
        name=_plain(entry.summary_override) or _plain(entry.summary) or entry.id[:NAME_LENGTH],
        color=color if _COLOR.fullmatch(color) else None,
        role=_ROLES[entry.access_role],
        main=entry.primary,
        instance=instance_in(entry.description),
    )


def _plain(name: str) -> str:
    """Without control characters, some of which PostgreSQL refuses."""
    return "".join(letter for letter in name if letter.isprintable()).strip()[:NAME_LENGTH].strip()
