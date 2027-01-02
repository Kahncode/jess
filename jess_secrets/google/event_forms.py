"""The forms of the writes the broker sends to Google Calendar, and of an event as Google has it (tech §5.1)."""

from dataclasses import dataclass, field
from datetime import date
from typing import Annotated, ClassVar, Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, Field, StringConstraints, model_validator

from shared.calendar_contract import JESS_CALENDAR_NAME, JESS_PROPERTY, EventChange, EventTime
from shared.secrets_contract import Data


class _When(Data):
    date: Annotated[str, StringConstraints(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")] | None = None
    dateTime: (  # noqa: N815 - Google's name
        Annotated[str, StringConstraints(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$")] | None
    ) = None

    def read(self) -> _Moment:
        return _Moment.model_validate({"on": self.date, "at": self.dateTime})


class _Moment(BaseModel):
    on: date | None
    at: AwareDatetime | None


class _Private(Data):
    item: Annotated[UUID, Field(alias=JESS_PROPERTY)]


class _Properties(Data):
    private: _Private


class _ChangedPrivate(Data):
    # None takes it off
    item: Annotated[UUID | None, Field(alias=JESS_PROPERTY)]


class _ChangedProperties(Data):
    private: _ChangedPrivate


class Guest(Data):
    """Someone invited, as Google has them. A new one is an address and no more."""

    email: Annotated[str, StringConstraints(pattern=r"^[^\s@]+@[^\s@]+$", max_length=320)]
    displayName: str | None = None  # noqa: N815
    optional: bool | None = None
    resource: bool | None = None
    responseStatus: str | None = None  # noqa: N815
    comment: str | None = None
    additionalGuests: int | None = None  # noqa: N815

    @property
    def address(self) -> str:
        return self.email.lower()


class Change(Data):
    """Every field Jess may write. No attachment, colour or repetition."""

    summary: Annotated[str, StringConstraints(max_length=1000)] = ""
    description: Annotated[str, StringConstraints(max_length=8192)] = ""
    location: Annotated[str, StringConstraints(max_length=1000)] = ""
    start: _When | None = None
    end: _When | None = None
    transparency: Literal["opaque", "transparent"] = "opaque"
    # Brings a deleted one back
    status: Literal["confirmed"] = "confirmed"
    extendedProperties: _ChangedProperties | None = None  # noqa: N815
    # The whole list, as Google takes it: whom that adds or removes shows only beside the event as it is
    attendees: Annotated[tuple[Guest, ...], Field(max_length=300)] | None = None

    @property
    def about_item(self) -> bool:
        return "extendedProperties" in self.model_fields_set

    @property
    def takes_item_off(self) -> bool:
        given = self.extendedProperties
        return self.about_item and (given is None or given.private.item is None)

    def says(self) -> EventChange:
        """The same in Jess's own terms, to compare with the effect it is for. Raises a `ValidationError` for no date."""
        given = self.model_fields_set
        return EventChange(
            title=self.summary if "summary" in given else None,
            description=self.description if "description" in given else None,
            place=self.location if "location" in given else None,
            starts=_time(self.start),
            ends=_time(self.end),
            busy=self.transparency == "opaque" if "transparency" in given else None,
            brings_back="status" in given,
        )


def _time(when: _When | None) -> EventTime | None:
    if when is None:
        return None
    read = when.read()
    return EventTime(on=read.on, at=read.at)


class _OutOfOffice(Data):
    """Google would decline every meeting of those days by itself, unless told not to: only you decline one."""

    autoDeclineMode: Literal["declineNone"]  # noqa: N815


class NewEvent(Change):
    id: Annotated[str, StringConstraints(pattern=r"^[a-v0-9]{5,1024}$")]
    start: _When  # pyright: ignore[reportGeneralTypeIssues, reportIncompatibleVariableOverride]
    end: _When  # pyright: ignore[reportGeneralTypeIssues, reportIncompatibleVariableOverride]
    # None: an event of yours, never one of Jess's own
    extendedProperties: _Properties | None = None  # noqa: N815  # pyright: ignore[reportIncompatibleVariableOverride]
    # One of any other kind isn't Jess's to make
    eventType: Literal["outOfOffice"] | None = None  # noqa: N815
    outOfOfficeProperties: _OutOfOffice | None = None  # noqa: N815

    @model_validator(mode="after")
    def _out_of_office(self) -> Self:
        said = {"eventType", "outOfOfficeProperties"} & self.model_fields_set
        if not said:
            return self
        on_days = self.start.date is not None or self.end.date is not None
        if self.eventType is None or self.outOfOfficeProperties is None or on_days or self.attendees or self.about_item:
            msg = "An out of office is at times, yours alone, and declines nobody"
            raise ValueError(msg)
        return self

    def says(self) -> EventChange:
        added = tuple(sorted(each.address for each in self.attendees or ()))
        return super().says().model_copy(update={"adds_guests": added, "out_of_office": self.eventType is not None})


class NewCalendar(Data):
    summary: Annotated[str, StringConstraints(pattern=f"^{JESS_CALENDAR_NAME}$")]
    description: Annotated[str, StringConstraints(max_length=1000)]
    timeZone: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_+/-]{1,64}$")]  # noqa: N815


class _KeptProperties(BaseModel):
    private: dict[str, str] = {}


class _Person(BaseModel):
    email: str = ""
    # You, as Google says it of the calendar the event is read in
    is_self: bool = Field(default=False, alias="self")


class _Attendee(_Person):
    displayName: str | None = None  # noqa: N815
    optional: bool | None = None
    resource: bool | None = None
    responseStatus: str | None = None  # noqa: N815
    comment: str | None = None
    additionalGuests: int | None = None  # noqa: N815

    def is_same(self, guest: Guest) -> bool:
        return self.model_dump(exclude={"is_self"}) == guest.model_dump()


class Kept(BaseModel):
    """An event as it is at Google: whose it is, and whether it has guests."""

    FIELDS: ClassVar = (
        "etag,status,organizer(email,self),attendeesOmitted,extendedProperties(private),"
        "attendees(email,self,displayName,optional,resource,responseStatus,comment,additionalGuests)"
    )

    etag: str
    status: str = "confirmed"
    organizer: _Person | None = None
    attendees: list[_Attendee] = []
    attendees_omitted: bool = Field(default=False, alias="attendeesOmitted")
    properties: _KeptProperties = Field(default=_KeptProperties(), alias="extendedProperties")

    @property
    def deleted(self) -> bool:
        return self.status == "cancelled"

    @property
    def is_jesss(self) -> bool:
        return bool(self.properties.private.get(JESS_PROPERTY))


@dataclass(frozen=True)
class Write:
    """A write whose own form is in order: where it goes is checked next (`jess_secrets.google.writes`)."""

    # None: a new calendar
    calendar_id: str | None
    # None: a new event
    event_id: str | None
    etag: str | None
    body: bytes
    # What it does to the event
    change: EventChange = field(default_factory=EventChange)
    # Its guests are emailed
    emails: bool = False
    # It says for which item the event is, or that it is for none any more: one of Jess's own
    about_item: bool = False
    # The event is no longer marked as one Jess made for an item: in the Jess calendar only
    takes_item_off: bool = False
    # Everyone invited once it is made; None: it leaves the guest list alone
    attendees: tuple[Guest, ...] | None = None

    @property
    def headers(self) -> dict[str, str]:
        content = {"Content-Type": "application/json"} if self.body else {}
        return content | ({"If-Match": self.etag} if self.etag else {})
