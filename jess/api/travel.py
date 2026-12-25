"""
`/api/travel-rules` and `/api/travel` (tech §3.7): how you get around, and the trips to and from what has a place.

The rules are read with their defaults, and changed by giving only what changes.
"""

from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import AwareDatetime, BaseModel

from jess.api.calendar import LONGEST
from jess.api.dependencies import Session
from jess.api.items import REFUSED
from jess.api.written import Written
from jess.commands import Actor, execute
from jess.commands.secrets.client import SecretsClient
from jess.commands.series import clock
from jess.commands.travel.changing import change_mode
from jess.commands.travel.other_ways import TripWay, read_ways
from jess.commands.travel.rules import ChangeTravelRules, TravelMode, TravelRules, read_travel_rules
from jess.commands.travel.views import TripView, read_trips
from jess.commands.travel.writing import KNOWN
from jess.providers.events import Period

router = APIRouter(tags=["scheduling"])


@router.get("/travel-rules")
async def get_travel_rules(session: Session) -> TravelRules:
    return await read_travel_rules(session)


@router.patch("/travel-rules")
async def change_travel_rules(session: Session, body: ChangeTravelRules) -> Written[TravelRules]:
    done = await execute(session, body, actor=Actor.YOU)
    return Written.of(done)


@router.get("/travel")
async def get_travel(
    session: Session,
    starts_at: Annotated[AwareDatetime, Query(description="The first moment, with its offset")],
    ends_at: Annotated[AwareDatetime, Query(description="The moment after the last, at most 100 days later")],
) -> list[TripView]:
    """The trips of a period, and why an event or a block has no time for its own."""
    if not timedelta(0) < ends_at - starts_at <= LONGEST:
        raise HTTPException(HTTPStatus.UNPROCESSABLE_ENTITY, "The period must end after it starts, within 100 days")
    return await read_trips(session, Period(starts_at=starts_at, ends_at=ends_at))


@router.get("/travel/{trip_id}/ways", responses=REFUSED)
async def get_ways(request: Request, session: Session, trip_id: UUID) -> list[TripWay]:
    """How long the trip takes by each mode, or why it isn't known. 409 `trip_over` once it is past or its event changed."""
    client: SecretsClient = request.app.state.secrets
    return await read_ways(session, client, KNOWN, trip_id, clock.now())


class AskedMode(BaseModel):
    # None: by your rules again
    mode: TravelMode | None


@router.post("/travel/{trip_id}/mode", responses=REFUSED)
async def change_trip_mode(request: Request, session: Session, trip_id: UUID, body: AskedMode) -> Written[None]:
    """One trip by another mode, worked out again. 409 `trip_over` once it is past, or its event has changed."""
    client: SecretsClient = request.app.state.secrets
    now = datetime.now(UTC)
    return Written.of(await change_mode(session, client, KNOWN, trip_id, body.mode, now=now))
