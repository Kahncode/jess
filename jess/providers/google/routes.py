"""Google Maps' travel times, from the Routes API. Each request asks only for the times read here."""

import re
from datetime import datetime, timedelta
from typing import Annotated, Any

from pydantic import AwareDatetime, BaseModel, BeforeValidator, Field

from jess.providers.google.maps import read_maps
from jess.providers.link import Link
from jess.providers.places import Position
from jess.providers.routes import Journey, Moment, NoTimetableError, RouteMode

_ADDRESS = "https://routes.googleapis.com/directions/v2:computeRoutes"
_MODES = {
    RouteMode.BIKE: "BICYCLE",
    RouteMode.TRANSIT: "TRANSIT",
    RouteMode.DRIVING: "DRIVE",
    RouteMode.WALKING: "WALK",
}
_STEPS = "routes.legs.steps"
_DURATION = "routes.duration"
_WITH_STOPS = ",".join(
    (
        _DURATION,
        f"{_STEPS}.staticDuration",
        f"{_STEPS}.transitDetails.stopDetails.departureTime",
        f"{_STEPS}.transitDetails.stopDetails.arrivalTime",
    )
)
# How far Google knows public transport
_TIMETABLE_BACK, _TIMETABLE_AHEAD = timedelta(days=7), timedelta(days=100)
# Google refuses to have you leave by car in the past, which now is by the time it reads it
_SOON = timedelta(minutes=1)


def _read_duration(value: object) -> timedelta:
    """Google writes `900s`, or `3.5s`."""
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{1,9}(\.[0-9]{1,9})?s", value):
        msg = "Not a duration"
        raise ValueError(msg)
    return timedelta(seconds=float(value[:-1]))


_Duration = Annotated[timedelta, BeforeValidator(_read_duration)]


class _Stops(BaseModel):
    departure: AwareDatetime = Field(alias="departureTime")
    arrival: AwareDatetime = Field(alias="arrivalTime")


class _Transit(BaseModel):
    stops: _Stops = Field(alias="stopDetails")


class _Step(BaseModel):
    lasts: _Duration = Field(default=timedelta(), alias="staticDuration")
    transit: _Transit | None = Field(default=None, alias="transitDetails")


class _Leg(BaseModel):
    steps: list[_Step] = []


class _Route(BaseModel):
    duration: _Duration
    legs: list[_Leg] = []


class _Routes(BaseModel):
    routes: list[_Route] = []


class GoogleRoutes:
    def __init__(self, link: Link) -> None:
        self._link = link

    async def duration(self, journey: Journey, mode: RouteMode, now: datetime) -> timedelta | None:
        when, transit = journey.when, mode is RouteMode.TRANSIT
        if transit and not now - _TIMETABLE_BACK < when.at < now + _TIMETABLE_AHEAD:
            raise NoTimetableError
        body: dict[str, Any] = {
            "origin": _waypoint(journey.origin),
            "destination": _waypoint(journey.destination),
            "travelMode": _MODES[mode],
        }
        if transit:
            body["arrivalTime" if when.arriving else "departureTime"] = when.at.isoformat()
        elif mode is RouteMode.DRIVING:
            body["routingPreference"] = "TRAFFIC_AWARE"
            if when.at > now + _SOON:
                body["departureTime"] = when.at.isoformat()
        fields = {"fields": _WITH_STOPS if transit else _DURATION}
        found = read_maps(await self._link.send("POST", _ADDRESS, fields, body), _Routes).routes
        if not found:
            return None
        return _with_waiting(found[0], when) if transit else found[0].duration


def _waypoint(position: Position) -> dict[str, Any]:
    return {"location": {"latLng": {"latitude": position.latitude, "longitude": position.longitude}}}


def _with_waiting(route: _Route, when: Moment) -> timedelta:
    """Google's own duration leaves out the wait for the first departure, or after an arrival ahead of time."""
    steps = [step for leg in route.legs for step in leg.steps]
    rides = [(index, step.transit.stops) for index, step in enumerate(steps) if step.transit]
    if not rides:
        return route.duration  # on foot all the way
    (first, start), (last, end) = rides[0], rides[-1]
    if when.arriving:
        leaving = start.departure - sum((step.lasts for step in steps[:first]), timedelta())
        return max(route.duration, when.at - leaving)
    arriving = end.arrival + sum((step.lasts for step in steps[last + 1 :]), timedelta())
    return max(route.duration, arriving - when.at)
