"""
Your trips, added, changed and removed (features §7b): only ever on your yes, as a trip moves what follows you.

A trip is kept under a project: the one given, or a new one named after the place. Removing a trip leaves its project.
"""

import uuid
from typing import Annotated, Any, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, StringConstraints
from sqlalchemy import delete, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import OPEN_STATUSES, OriginKind, Preset
from jess.commands.items.create import CreateItem, example_space
from jess.commands.layer import Actor, Command, CommandError, Done, NotFoundError, execute
from jess.commands.settings import TimeZone
from jess.commands.trips.travels import PartOfTrip
from jess.db.models import Item, Space
from jess.db.trip_models import Trip, TripEvent
from jess.db.user import require_user

# A name, never an address of the web nor a control character: it may be someone else's word
PlaceName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80, pattern=r"^[^\x00-\x1f\x7f-\x9f<>:/@]*$")
]
BaseAddress = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500, pattern=r"^[^\x00-\x1f\x7f-\x9f]*$")
]


class TripView(BaseModel):
    id: UUID
    place: str
    time_zone: str
    # You keep home's time there
    home_time: bool
    starts_at: AwareDatetime
    # None: until your device is back in home's time zone
    ends_at: AwareDatetime | None
    base_address: str | None
    project_id: UUID
    # Its place and its address may be someone else's words
    untrusted: bool


class TripNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such trip")


class EndsBeforeItStartsError(CommandError):
    status = 422
    code = "ends_before_it_starts"

    def __init__(self) -> None:
        super().__init__("A trip ends after it starts")


class NotAProjectError(CommandError):
    status = 422
    code = "not_a_project"

    def __init__(self) -> None:
        super().__init__("A trip is kept under a project of yours that is still open")


async def list_trips(session: AsyncSession) -> list[TripView]:
    query = select(Trip).order_by(Trip.starts_at, Trip.id).execution_options(populate_existing=True)
    return [_view(row) for row in (await session.execute(query)).scalars()]


async def get_trip(session: AsyncSession, trip_id: UUID, *, lock: bool = False) -> TripView:
    query = select(Trip).where(Trip.id == trip_id).execution_options(populate_existing=True)
    row = (await session.execute(query.with_for_update() if lock else query)).scalar_one_or_none()
    if row is None:
        raise TripNotFoundError
    return _view(row)


def _view(row: Trip) -> TripView:
    return TripView.model_validate(row, from_attributes=True)


async def is_open_project(session: AsyncSession, item_id: UUID) -> bool:
    query = select(Item.id).where(Item.id == item_id, Item.preset == Preset.PROJECT, Item.status.in_(OPEN_STATUSES))
    return (await session.execute(query)).first() is not None


class AddTrip(Command[TripView]):
    command = "trips.add"
    only_yours = True
    place: PlaceName
    time_zone: TimeZone
    home_time: bool = False
    starts_at: AwareDatetime
    ends_at: AwareDatetime | None
    base_address: BaseAddress | None = None
    # None: a new one, in the space
    project_id: UUID | None = None
    # None: your first
    space_id: UUID | None = None
    untrusted: bool = False
    events: tuple[PartOfTrip, ...] = ()

    async def apply(self, session: AsyncSession) -> Done[TripView]:
        if self.ends_at is not None and self.ends_at <= self.starts_at:
            raise EndsBeforeItStartsError
        if self.project_id is not None and not await is_open_project(session, self.project_id):
            raise NotAProjectError
        trip_id, project_id = uuid.uuid7(), self.project_id or await self._new_project(session)
        values = self.model_dump(exclude={"events", "project_id", "space_id"})
        owner = {"id": trip_id, "user_id": await require_user(session)}
        await session.execute(insert(Trip).values(**owner, **values, project_id=project_id))
        await keep_events(session, trip_id, self.events)
        return Done(f"Added your trip to {self.place}", await get_trip(session, trip_id))

    async def _new_project(self, session: AsyncSession) -> UUID:
        space_id = self.space_id or (await session.execute(select(Space.id).order_by(Space.id).limit(1))).scalar_one()
        origin: dict[str, Any] = {}
        if self.untrusted:
            origin = {"origin_kind": OriginKind.EXTRACTED, "tainted": True}
        new = CreateItem(title=self.place, preset=Preset.PROJECT, space_id=space_id, **origin)
        return (await new.apply(session)).value.id

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(
            place="Lisbon",
            time_zone="Europe/Lisbon",
            starts_at="2027-01-11T09:00:00+01:00",  # pyright: ignore[reportArgumentType]
            ends_at="2027-01-15T22:00:00+01:00",  # pyright: ignore[reportArgumentType]
            base_address="Rua do Exemplo 1, Lisbon",
            space_id=await example_space(session),
            events=(_EXAMPLE_EVENT,),
        )


_EXAMPLE_EVENT = PartOfTrip.model_validate(
    {
        "event_id": "01970000-0000-7000-8000-000000000001",
        "calendar_id": "01970000-0000-7000-8000-000000000002",
        "part": "goes",
        "starts_at": "2027-01-11T09:00:00+01:00",
        "ends_at": "2027-01-11T12:00:00+01:00",
    }
)


class TripChanges(BaseModel):
    """What changes of a trip: only what is given. No address: `base_address` given as null."""

    place: PlaceName | None = None
    time_zone: TimeZone | None = None
    home_time: bool = False
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    base_address: BaseAddress | None = None
    project_id: UUID | None = None
    # Whether its place or its address may be someone else's words
    untrusted: bool | None = None


_NEEDED = frozenset({"place", "time_zone", "starts_at", "project_id", "untrusted"})


class ChangeTrip(Command[TripView], TripChanges):
    command = "trips.change"
    only_yours = True
    trip_id: UUID
    # Those it has from now on; None: as they are
    events: tuple[PartOfTrip, ...] | None = None

    async def apply(self, session: AsyncSession) -> Done[TripView]:
        trip = await get_trip(session, self.trip_id, lock=True)
        given = {
            name: getattr(self, name)
            for name in TripChanges.model_fields
            if name in self.model_fields_set and not (name in _NEEDED and getattr(self, name) is None)
        }
        if self.project_id is not None and not await is_open_project(session, self.project_id):
            raise NotAProjectError
        starts_at, ends_at = given.get("starts_at", trip.starts_at), given.get("ends_at", trip.ends_at)
        if ends_at is not None and ends_at <= starts_at:
            raise EndsBeforeItStartsError
        if given:
            await session.execute(update(Trip).where(Trip.id == trip.id).values(**given))
        if self.events is not None:
            await keep_events(session, trip.id, self.events)
        return Done(f"Changed your trip to {given.get('place', trip.place)}", await get_trip(session, trip.id))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        trip = await example_trip(session)
        return cls(trip_id=trip.id, place="Porto", home_time=True, base_address=None)


class RemoveTrip(Command[None]):
    """What follows you is in home's time zone again. Its project stays."""

    command = "trips.remove"
    only_yours = True
    trip_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        trip = await get_trip(session, self.trip_id, lock=True)
        await session.execute(delete(TripEvent).where(TripEvent.trip_id == trip.id))
        await session.execute(delete(Trip).where(Trip.id == trip.id))
        return Done(f"Removed your trip to {trip.place}", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(trip_id=(await example_trip(session)).id)


class FollowFlights(Command[TripView]):
    """The flights of a trip you said yes to moved: its times follow, and its events are as they are now."""

    command = "trips.follow"
    trip_id: UUID
    starts_at: AwareDatetime
    ends_at: AwareDatetime | None
    events: tuple[PartOfTrip, ...]

    async def apply(self, session: AsyncSession) -> Done[TripView]:
        trip = await get_trip(session, self.trip_id, lock=True)
        if self.ends_at is not None and self.ends_at <= self.starts_at:
            raise EndsBeforeItStartsError
        times = {"starts_at": self.starts_at, "ends_at": self.ends_at}
        await session.execute(update(Trip).where(Trip.id == trip.id).values(**times))
        await keep_events(session, trip.id, self.events)
        return Done(f"Moved your trip to {trip.place} with your calendar", await get_trip(session, trip.id))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        trip = await example_trip(session)
        return cls(trip_id=trip.id, starts_at=trip.starts_at, ends_at=None, events=())


async def keep_events(session: AsyncSession, trip_id: UUID, events: tuple[PartOfTrip, ...]) -> None:
    """In the place of those it had. One that another trip has stays there."""
    await session.execute(delete(TripEvent).where(TripEvent.trip_id == trip_id))
    taken = select(TripEvent.event_id).where(TripEvent.event_id.in_([each.event_id for each in events]))
    elsewhere = set((await session.execute(taken)).scalars())
    owner = {"user_id": await require_user(session), "trip_id": trip_id}
    for each in events:
        if each.event_id not in elsewhere:
            await session.execute(insert(TripEvent).values(id=uuid.uuid7(), **owner, **each.model_dump()))


async def example_trip(session: AsyncSession) -> TripView:
    return (await execute(session, await AddTrip.example(session), actor=Actor.YOU)).value
