"""A trip to add, change or remove, proposed: the yes makes exactly the change on the card (features §7b)."""

import hashlib
from datetime import date, timedelta
from typing import Annotated, Any, Self
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.kinds import ApprovalKind, register_kind
from jess.commands.decisions.templates import ApprovePayload, Fact
from jess.commands.decisions.views import DecisionView
from jess.commands.items.common import get_item
from jess.commands.layer import Command, CommandError, Done
from jess.commands.proposals.asking import ChangedSinceAskedError, propose
from jess.commands.runs.cards import day_words
from jess.commands.scheduling.hours import TimeOfDay
from jess.commands.series.rules import comes_at
from jess.commands.settings import TimeZone
from jess.commands.trips.commands import (
    AddTrip,
    BaseAddress,
    ChangeTrip,
    PlaceName,
    RemoveTrip,
    TripView,
    example_trip,
    get_trip,
)
from jess.commands.trips.projects import project_for
from jess.commands.zones import home_zone

_DAY = timedelta(days=1)


class _Days(BaseModel):
    """The days of a trip, whole without times: from the first morning to the last evening. Times are on home's clock."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    first_day: date
    last_day: date
    leaves_at: TimeOfDay | None = None
    back_at: TimeOfDay | None = None

    @model_validator(mode="after")
    def _a_night(self) -> Self:
        if self.last_day <= self.first_day:
            msg = "A trip has at least one night away: its last day is after its first"
            raise ValueError(msg)
        return self


class NewTrip(_Days):
    # The city or the area, and its time zone, such as Europe/Lisbon
    place: PlaceName
    time_zone: TimeZone
    # The user plans in home's time there
    home_time: bool = False
    # Where the user stays
    base_address: BaseAddress | None = None
    # The user said there is a bike for them there. By itself, they go on foot and by public transport
    bike: bool = False
    # A project it is for. Null: the one named after the place, or else a new one
    project_id: UUID | None = None


class TripChange(BaseModel):
    """A trip to change: only what is given. The days go together."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    trip_id: UUID
    place: PlaceName | None = None
    time_zone: TimeZone | None = None
    home_time: bool | None = None
    days: Annotated[_Days | None, Field(description="All of its days and times, when one changes")] = None
    base_address: BaseAddress | None = None
    bike: bool | None = None
    project_id: UUID | None = None


class TripToRemove(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    trip_id: UUID


class NothingToChangeError(CommandError):
    status = 422
    code = "nothing_to_change"

    def __init__(self) -> None:
        super().__init__("The trip is so already")


class ApprovedTrip(Command[None]):
    """The change on the card. Refused when the trip isn't as the card said it was."""

    command = "proposals.change_trip"
    only_yours = True
    # The trip there is, to change or remove; None: a new one
    was: TripView | None
    # What it becomes; None: it is removed. For a new one, its project is in `project_id`
    to: TripView | None
    project_id: UUID | None = None
    # For the card's words: home's zone, and the project's title
    home: TimeZone
    project: str | None = None

    async def apply(self, session: AsyncSession) -> Done[None]:
        if self.was is not None and await get_trip(session, self.was.id) != self.was:
            raise ChangedSinceAskedError
        done = await self._change().apply(session)
        return Done(done.summary, None)

    def _change(self) -> Command[Any]:
        if self.to is None:
            assert self.was is not None  # noqa: S101 - a change has one of the two
            return RemoveTrip(trip_id=self.was.id)
        given = self.to.model_dump(exclude={"id", "project_id"}) | {"project_id": self.project_id}
        if self.was is None:
            return AddTrip.model_validate(given)
        return ChangeTrip.model_validate(given | {"trip_id": self.was.id})

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        trip = await example_trip(session)
        return cls(was=trip, to=trip.model_copy(update={"place": "Porto"}), home="Europe/Paris")


class TripKind(ApprovalKind):
    name = "proposals.trip"
    own_times = ("expires_at",)
    undated = "Nothing changes until you say yes, whenever that is"

    def describe(self, action: Command[Any]) -> ApprovePayload:
        if not isinstance(action, ApprovedTrip):
            msg = f"{self.name} approves a change to a trip"
            raise TypeError(msg)
        trip = action.to or action.was
        assert trip is not None  # noqa: S101 - a change has one of the two
        facts = []
        if action.was is not None:
            facts.append(Fact(label="Now", value=_said(action.was, action.home)))
        if action.to is not None:
            facts.append(Fact(label="New", value=_said(action.to, action.home)))
            facts.append(Fact(label="Your hours there", value=_hours(action.to)))
            if action.to.base_address:
                facts.append(Fact(label="You stay at", value=action.to.base_address[:200]))
            if action.to.bike or (action.was is not None and action.was.bike):
                bike = "By bike too" if action.to.bike else "On foot and by public transport"
                facts.append(Fact(label="You get around", value=bike))
        if action.project:
            facts.append(Fact(label="Project", value=action.project[:200]))
        verb = "Add the" if action.was is None else "Remove your" if action.to is None else "Change your"
        yes = verb.partition(" ")[0]
        title = f"{verb} trip to {(action.was or trip).place}?"
        return ApprovePayload(title=title, facts=facts, yes_label=yes, no_label="Keep as is")


TRIP = register_kind(TripKind())


def _said(trip: TripView, home: str) -> str:
    zone = ZoneInfo(home)
    starts = trip.starts_at.astimezone(zone)
    if trip.ends_at is None:
        return f"{trip.place}, from {day_words(starts)} {starts:%H:%M} until you're back"[:200]
    ends = trip.ends_at.astimezone(zone)
    return f"{trip.place}, {day_words(starts)} {starts:%H:%M} to {day_words(ends)} {ends:%H:%M}"[:200]


def _hours(trip: TripView) -> str:
    return "In home's time" if trip.home_time else f"In the time zone {trip.time_zone}"


def _moments(days: _Days, home: ZoneInfo) -> dict[str, Any]:
    ends_at = (
        comes_at(days.last_day, days.back_at, home) if days.back_at else comes_at(days.last_day + _DAY, None, home)
    )
    return {"starts_at": comes_at(days.first_day, days.leaves_at, home), "ends_at": ends_at}


async def _ask(session: AsyncSession, action: ApprovedTrip, about: str) -> DecisionView | None:
    title = None if action.project_id is None else (await get_item(session, action.project_id)).title
    return await propose(session, TRIP, action.model_copy(update={"project": title}), about)


async def propose_new_trip(session: AsyncSession, new: NewTrip, *, untrusted: bool) -> DecisionView | None:
    """`untrusted`: the run read someone else's words, which the place and the address may then be."""
    home = await home_zone(session)
    # Its id is its content's: the same trip asked for twice is one matter
    trip_id = UUID(bytes=hashlib.sha256(new.model_dump_json().encode()).digest()[:16])
    project_id = new.project_id or (found[0] if (found := await project_for(session, new.place)) else None)
    to = TripView(
        id=trip_id,
        place=new.place,
        time_zone=new.time_zone,
        home_time=new.home_time,
        base_address=new.base_address,
        bike=new.bike,
        # Until the yes makes one
        project_id=project_id or trip_id,
        untrusted=untrusted,
        **_moments(new, home),
    )
    action = ApprovedTrip(was=None, to=to, project_id=project_id, home=home.key)
    return await _ask(session, action, str(trip_id))


async def propose_trip_change(session: AsyncSession, change: TripChange, *, untrusted: bool) -> DecisionView | None:
    home, was = await home_zone(session), await get_trip(session, change.trip_id)
    given = {
        name: getattr(change, name)
        for name in change.model_fields_set - {"trip_id", "days"}
        if name == "base_address" or getattr(change, name) is not None
    }
    given |= _moments(change.days, home) if change.days else {}
    to = was.model_copy(update=given)
    if to == was:
        raise NothingToChangeError
    to = to.model_copy(update={"untrusted": was.untrusted or untrusted})
    action = ApprovedTrip(was=was, to=to, project_id=change.project_id or was.project_id, home=home.key)
    return await _ask(session, action, str(was.id))


async def propose_no_trip(session: AsyncSession, trip: TripToRemove) -> DecisionView | None:
    was = await get_trip(session, trip.trip_id)
    home = (await home_zone(session)).key
    return await _ask(session, ApprovedTrip(was=was, to=None, home=home), str(was.id))
