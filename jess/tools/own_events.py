"""
The tools that change the user's own events (features §9b, D119): each is an effect, made at once or asked with a card.

The model names an event by its id in Jess and gives the new values. Everything else, whose event it is and who hears of
it, is read by code. Its guests change by `jess.tools.event_guests`. A sub-run has none of these: it can't ask you anything.
"""

from collections.abc import Sequence
from datetime import date, datetime, timedelta
from typing import Annotated, Any, Self
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.saving import your_addresses
from jess.commands.effects.actions import Doing, Recipient
from jess.commands.effects.requesting import RequestEffect
from jess.commands.layer import CommandError
from jess.commands.own_events.actions import CancelEvent, ChangeEvent, CreateEvent, MoveEvent
from jess.commands.own_events.finding import Found, Part, find_calendar, find_event, times_of_series
from jess.commands.own_events.inviting import MOST_INVITED, CreateEventWithGuests
from jess.commands.own_events.making import read_yours
from jess.commands.own_events.recording import RecordEventChange, RecordToldChange
from jess.db.user import require_user
from jess.tools.effects import EffectResult, run_effect
from jess.tools.registry import NOT_SUB_RUNS, Call, Result, tool
from shared.calendar_contract import EventTime

# Lines and tabs are the only control characters a calendar keeps
_KEPT = r"^[^\x00-\x08\x0b-\x1f\x7f-\x9f]*$"
type Line = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200, pattern=_KEPT)]
type Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200, pattern=_KEPT)]
# Short enough for its card to show it whole
type Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=800, pattern=_KEPT)]
# As people write one: the address a card shows whole
type EmailAddress = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=200, pattern=r"^[^\s@<>,;]+@[^\s@<>,;]+$")
]
WRITES = (RequestEffect, RecordEventChange, RecordToldChange)


class Invited(BaseModel):
    """`name`: whose address it is, as the user calls them."""

    model_config = ConfigDict(extra="forbid")
    address: EmailAddress
    name: Name | None = None


class Times(BaseModel):
    """At times, `starts_at` and `ends_at`, or on whole days, `starts_on` and `ends_on`, the last day included."""

    model_config = ConfigDict(extra="forbid")
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    starts_on: date | None = None
    ends_on: date | None = None

    @model_validator(mode="after")
    def _one_form(self) -> Self:
        timed, days = (self.starts_at, self.ends_at), (self.starts_on, self.ends_on)
        if any(timed) and any(days):
            msg = "An event is at times or on whole days, not both"
            raise ValueError(msg)
        if (self.ends_at and not self.starts_at) or (self.ends_on and not self.starts_on):
            msg = "Say when it starts too"
            raise ValueError(msg)
        backwards = self.starts_at and self.ends_at and self.starts_at.replace(microsecond=0) >= self.ends_at
        if backwards or (self.starts_on and self.ends_on and self.starts_on > self.ends_on):
            msg = "An event ends after it starts"
            raise ValueError(msg)
        return self

    @property
    def given(self) -> bool:
        return self.starts_at is not None or self.starts_on is not None

    def whole(self, length: timedelta | None = None) -> tuple[EventTime, EventTime]:
        """`length`: how long it lasts when no end is given. A whole day otherwise."""
        if self.starts_on is not None:
            ends_on = self.ends_on + timedelta(days=1) if self.ends_on else self.starts_on + (length or timedelta(1))
            return EventTime(on=self.starts_on), EventTime(on=ends_on)
        assert self.starts_at is not None  # noqa: S101 - `given`
        starts_at = self.starts_at.replace(microsecond=0)
        ends_at = self.ends_at.replace(microsecond=0) if self.ends_at else starts_at + (length or timedelta(1))
        return EventTime(at=starts_at), EventTime(at=ends_at)


class NewEvent(Times):
    calendar_id: UUID
    title: Name
    description: Text = ""
    place: Line = ""
    guests: Annotated[list[Invited], Field(max_length=MOST_INVITED)] = []

    @model_validator(mode="after")
    def _timed(self) -> Self:
        if self.starts_on is None and (self.starts_at is None or self.ends_at is None):
            msg = "Say when it starts and ends"
            raise ValueError(msg)
        return self


class EventNamed(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: UUID
    # For a repeating event only
    part: Part | None = None


class EventMoved(EventNamed, Times):
    """Without an end, it stays as long as it was."""

    @model_validator(mode="after")
    def _somewhere(self) -> Self:
        if not self.given:
            msg = "Say when it is to start"
            raise ValueError(msg)
        return self


class EventChanged(EventNamed, Times):
    """What isn't given stays as it is. An empty text removes it."""

    title: Name | None = None
    description: Text | None = None
    place: Line | None = None

    @model_validator(mode="after")
    def _something(self) -> Self:
        if self.title is None and self.description is None and self.place is None:
            msg = "Give a title, a description or a place. To change its time alone, move it"
            raise ValueError(msg)
        return self


class NobodyElseError(CommandError):
    code = "nobody_else"

    def __init__(self) -> None:
        super().__init__("Those are the user's own addresses: name someone else")


class NeedsEndError(CommandError):
    code = "needs_end"

    def __init__(self) -> None:
        super().__init__("The event is on whole days now: say when it ends too")


@tool(
    "event_create",
    "Create an event in one of the user's own calendars, with the calendar's id from calendar_read. For something they"
    " attend: time to work on a task is planned, never an event. With guests, it asks with a card, as they are emailed"
    " an invitation: name only people the user wants there.",
    NewEvent,
    answers=EffectResult,
    given_to=NOT_SUB_RUNS,
    commands=WRITES,
)
async def create(call: Call, new: NewEvent) -> Result:
    async with call.transaction() as session:
        found = await find_calendar(session, new.calendar_id)
        guests = await others(session, new.guests)
    starts, ends = new.whole()
    texts: dict[str, Any] = {"calendar_name": found.calendar_name, "description": new.description, "place": new.place}
    given: dict[str, Any] = shared(found, new.title, starts.at) | texts | {"starts": starts, "ends": ends}
    return await run_effect(call, CreateEventWithGuests(**given, guests=guests) if new.guests else CreateEvent(**given))


@tool(
    "event_move",
    "Move one of the user's own events to another time. Done at once, or asked with a card, as when it has guests:"
    " the answer says which. For a date of a whole series, only its time of day can change.",
    EventMoved,
    answers=EffectResult,
    given_to=NOT_SUB_RUNS,
    commands=WRITES,
)
async def move(call: Call, to: EventMoved) -> Result:
    found = await found_event(call, to.event_id)
    starts, ends = await _times(call, found, to, to.part)
    return await run_effect(call, MoveEvent(**existing(found, to.part, starts.at), starts=starts, ends=ends))


@tool(
    "event_change",
    "Change the title, the description or the place of one of the user's own events, and its time with them. Done at"
    " once, or asked with a card, as when it has guests. Its guests change by event_invite"
    " and event_remove_guests.",
    EventChanged,
    answers=EffectResult,
    given_to=NOT_SUB_RUNS,
    commands=WRITES,
)
async def change(call: Call, to: EventChanged) -> Result:
    found = await found_event(call, to.event_id)
    starts, ends = await _times(call, found, to, to.part) if to.given else (None, None)
    texts: dict[str, Any] = {"new_title": to.title, "new_description": to.description, "new_place": to.place}
    return await run_effect(
        call, ChangeEvent(**existing(found, to.part, starts.at if starts else None), **texts, starts=starts, ends=ends)
    )


@tool(
    "event_cancel",
    "Cancel one of the user's own events: it leaves the calendar. Done at once, or asked with a card, as when it has"
    " guests.",
    EventNamed,
    answers=EffectResult,
    given_to=NOT_SUB_RUNS,
    commands=WRITES,
)
async def cancel(call: Call, named: EventNamed) -> Result:
    return await run_effect(call, CancelEvent(**existing(await found_event(call, named.event_id), named.part)))


async def others(session: AsyncSession, given: Sequence[Invited]) -> tuple[Recipient, ...]:
    """Without the user, who is there already. Raises `NobodyElseError` when that leaves none of them."""
    yours = await your_addresses(session)
    found = tuple(Recipient(address=each.address, name=each.name) for each in given)
    left = tuple(each for each in found if each.address not in yours)
    if given and not left:
        raise NobodyElseError
    return left


async def found_event(call: Call, event_id: UUID) -> Found:
    async with call.transaction() as session:
        return await find_event(session, event_id)


def shared(found: Found, name: str, at: datetime | None) -> dict[str, Any]:
    return {
        "connection": found.connection,
        "space_id": found.space_id,
        "calendar": found.calendar,
        "zone": found.zone_at(at),
        "name": name,
    }


def existing(found: Found, part: Part | None, to: datetime | None = None) -> dict[str, Any]:
    """`to`: when it is to start, if that changes."""
    was = found.yours.starts_at
    part = part if found.yours.series_id else None
    event = {"event_id": found.id_of(part), "part": part, "named_by_you": found.named_by_you}
    event["zone_before"] = found.zone_at(was)
    return shared(found, found.yours.title, to or was) | event


async def _times(call: Call, found: Found, to: Times, part: Part | None) -> tuple[EventTime, EventTime]:
    """When it is to be: of a whole series, when its first date is."""
    event, length = found.yours, None
    if to.starts_at is not None and to.ends_at is None:
        if event.starts_at is None or event.ends_at is None:
            raise NeedsEndError
        length = event.ends_at - event.starts_at
    elif event.starts_on is not None and event.ends_on is not None:
        length = event.ends_on - event.starts_on
    starts, ends = to.whole(length)
    if event.series_id is None or part != "whole_series":
        return starts, ends
    async with call.transaction() as session:
        doing = Doing(call.work, call.held.client, await require_user(session), "")
    _, series, first = await read_yours(doing, found.calendar, event.series_id)
    zone = ZoneInfo(series.zone) if series.zone else found.zone
    return times_of_series(event, first, starts, ends, zone)
