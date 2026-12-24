"""`/api/calendar`: the events of your calendars, from Jess's copy, and how fresh it is (tech §2.3)."""

from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import AwareDatetime

from jess.api.dependencies import Session
from jess.commands.calendars.views import CalendarPeriod, EventsAhead, count_ahead, read_period
from jess.providers.events import Period

router = APIRouter(prefix="/calendar", tags=["calendar"])
# More than any view shows
LONGEST = timedelta(days=100)


@router.get("/events")
async def get_events(
    session: Session,
    starts_at: Annotated[AwareDatetime, Query(description="The first moment, with its offset")],
    ends_at: Annotated[AwareDatetime, Query(description="The moment after the last, at most 100 days later")],
) -> CalendarPeriod:
    """The events that touch a period, as last read, with every calendar's last read and what stops it."""
    if not timedelta(0) < ends_at - starts_at <= LONGEST:
        raise HTTPException(HTTPStatus.UNPROCESSABLE_ENTITY, "The period must end after it starts, within 100 days")
    return await read_period(session, Period(starts_at=starts_at, ends_at=ends_at))


@router.get("/ahead")
async def get_ahead(session: Session) -> list[EventsAhead]:
    """How many events of each account Jess knows of, from now to 12 months ahead."""
    return await count_ahead(session, datetime.now(UTC))
