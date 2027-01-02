"""
What sits beside a card about a trip: what the trip is, before your yes, and the tasks that wait until you are home.

Data only, as the rest of `jess.commands.decisions.beside`. The page of a trip gives the same of one of yours.
"""

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class TripPart(BaseModel):
    """An event of the trip: the way there (`goes`), a stay or the way back."""

    model_config = ConfigDict(frozen=True)
    event_id: UUID
    part: Literal["goes", "stays", "returns"]
    starts_at: datetime
    ends_at: datetime


class TripFacts(BaseModel):
    model_config = ConfigDict(frozen=True)
    place: str
    time_zone: str
    # None: you never said, and no device did
    home_zone: str | None
    starts_at: datetime
    # None: until you are back
    ends_at: datetime | None
    base_address: str | None
    bike: bool
    # The title of the one you have for it. None: a new one is made
    project: str | None
    events: list[TripPart]
    # Those planned lightly, by home's days
    travel_days: list[date]


class TripBeside(TripFacts):
    kind: Literal["trip"] = "trip"


class WaitingTask(BaseModel):
    model_config = ConfigDict(frozen=True)
    item_id: UUID
    title: str
    # Its project, or its space when it is on its own
    where: str


class WaitsBeside(BaseModel):
    """The tasks that wait until you are home: a yes may leave out any."""

    model_config = ConfigDict(frozen=True)
    kind: Literal["trip_waits"] = "trip_waits"
    trip_id: UUID
    items: list[WaitingTask]


class DeviceBeside(BaseModel):
    """Where your device says it is, without a trip there."""

    model_config = ConfigDict(frozen=True)
    kind: Literal["device_zone"] = "device_zone"
    time_zone: str
    home_zone: str
