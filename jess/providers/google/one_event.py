"""One Google event read by its id: what it says, whose it is and whom it invites."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, ValidationError

from jess.providers.events import DESCRIPTION_LENGTH, PLACE_LENGTH, TITLE_LENGTH
from jess.providers.google.events import Properties, When, plain
from jess.providers.writing import EventContent, KeptEvent
from shared.calendar_contract import JESS_PROPERTY

_NAME = 200


class _Someone(BaseModel):
    email: str = ""
    name: str = Field(default="", alias="displayName")
    is_self: bool = Field(default=False, alias="self")


class OneEvent(BaseModel):
    """A deleted one included: Google then may no longer say when it was."""

    status: Literal["confirmed", "tentative", "cancelled"] = "confirmed"
    etag: str
    summary: str = ""
    description: str = ""
    location: str = ""
    start: When | None = None
    end: When | None = None
    transparency: str = "opaque"
    organizer: _Someone = _Someone()
    attendees: list[_Someone] = []
    attendees_omitted: bool = Field(default=False, alias="attendeesOmitted")
    recurrence: list[str] = []
    properties: Properties = Field(default=Properties(), alias="extendedProperties")


def kept_event(event: OneEvent) -> KeptEvent:
    return KeptEvent(
        etag=event.etag,
        deleted=event.status == "cancelled",
        content=_content(event),
        yours=event.organizer.is_self,
        made_by_jess=JESS_PROPERTY in event.properties.private,
        guests=_guests(event),
        guest_names={each.email: name for each in event.attendees if (name := plain(each.name, _NAME).strip())},
        repeats=bool(event.recurrence),
        zone=event.start.zone if event.start else None,
    )


def _guests(event: OneEvent) -> tuple[str, ...] | None:
    others = [each for each in event.attendees if not each.is_self]
    if event.attendees_omitted or not all(each.email for each in others):
        return None
    return tuple(each.email for each in others)


def _content(event: OneEvent) -> EventContent | None:
    start, end = event.start or When(), event.end or When()
    try:
        return EventContent(
            item_id=UUID(item) if (item := event.properties.private.get(JESS_PROPERTY)) else None,
            title=plain(event.summary, TITLE_LENGTH),
            description=plain(event.description, DESCRIPTION_LENGTH),
            place=plain(event.location, PLACE_LENGTH),
            starts_at=start.at,
            ends_at=end.at,
            starts_on=start.day,
            ends_on=end.day,
            busy=event.transparency != "transparent",
        )
    except ValidationError, ValueError:
        return None
