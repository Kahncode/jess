"""
`/api/trips` (features §7b): your trips with the time zones you are in, and changing one. Your yes to one is its card's.
"""

from datetime import date
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from jess.api.dependencies import Session
from jess.api.items import REFUSED, run
from jess.api.written import Written
from jess.commands.settings import TimeZone
from jess.commands.trips.commands import BaseAddress, PlaceName, RemoveTrip
from jess.commands.trips.days import change_trip
from jess.commands.trips.pages import TripPage, TripsShown, read_trip_page, read_trips_shown
from jess.commands.trips.ticks import SetWait


class TripToChange(BaseModel):
    """Only what is given changes. Each day is on home's clock, and keeps its time. No address: null."""

    model_config = ConfigDict(extra="forbid")
    place: PlaceName | None = None
    time_zone: TimeZone | None = None
    # You keep home's time there
    home_time: bool | None = None
    first_day: date | None = None
    last_day: date | None = None
    base_address: BaseAddress | None = None
    bike: bool | None = None


class Waits(BaseModel):
    model_config = ConfigDict(extra="forbid")
    waits: bool


router = APIRouter(prefix="/trips", tags=["plan"])


@router.get("")
async def get_trips(session: Session) -> TripsShown:
    """All of them, past ones too, the earliest first."""
    return await read_trips_shown(session)


@router.get("/{trip_id}", responses=REFUSED)
async def get_trip(session: Session, trip_id: UUID) -> TripPage:
    return await read_trip_page(session, trip_id)


@router.patch("/{trip_id}", responses=REFUSED)
async def change(session: Session, trip_id: UUID, body: TripToChange) -> Written[None]:
    """What follows you moves with it, in the same change set. 422 `ends_before_it_starts`."""
    command = await change_trip(session, trip_id, **body.model_dump(exclude_unset=True))
    return (await run(session, command)).showing(None)


@router.delete("/{trip_id}", responses=REFUSED)
async def remove(session: Session, trip_id: UUID) -> Written[None]:
    """What follows you is in home's time again. Its project stays."""
    return await run(session, RemoveTrip(trip_id=trip_id))


@router.put("/{trip_id}/waits/{item_id}", responses=REFUSED)
async def set_wait(session: Session, trip_id: UUID, item_id: UUID, body: Waits) -> Written[None]:
    """Whether a task the trip lists waits until you are home, or is planned there."""
    return await run(session, SetWait(trip_id=trip_id, item_id=item_id, waits=body.waits))
