"""`/api/calendar`: the events of your calendars, from Jess's copy, and how fresh it is (tech §2.3)."""

from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import AwareDatetime

from jess.api.dependencies import Session
from jess.commands.calendars.views import CalendarEventView, CalendarPeriod, EventsAhead, count_ahead, read_period
from jess.commands.meeting_notes.views import MeetingNotes, notes_of
from jess.providers.events import Period

router = APIRouter(prefix="/calendar", tags=["calendar"])
# More than any view shows
LONGEST = timedelta(days=100)


class EventWithNotes(CalendarEventView):
    """What the app shows of an event. Never an agent's tool: the notes would reach whom it writes to."""

    # Before a meeting with other people, from its morning on
    notes: MeetingNotes | None


class PeriodShown(CalendarPeriod):
    events: list[EventWithNotes]  # pyright: ignore[reportIncompatibleVariableOverride]


@router.get("/events")
async def get_events(
    session: Session,
    starts_at: Annotated[AwareDatetime, Query(description="The first moment, with its offset")],
    ends_at: Annotated[AwareDatetime, Query(description="The moment after the last, at most 100 days later")],
) -> PeriodShown:
    """The events that touch a period, as last read, with every calendar's last read and what stops it, and the notes before each meeting."""
    if not timedelta(0) < ends_at - starts_at <= LONGEST:
        raise HTTPException(HTTPStatus.UNPROCESSABLE_ENTITY, "The period must end after it starts, within 100 days")
    found = await read_period(session, Period(starts_at=starts_at, ends_at=ends_at))
    notes = await notes_of(session, [each.id for each in found.events])
    events = [EventWithNotes(**each.model_dump(), notes=notes.get(each.id)) for each in found.events]
    return PeriodShown(events=events, blocks=found.blocks, calendars=found.calendars)


@router.get("/ahead")
async def get_ahead(session: Session) -> list[EventsAhead]:
    """How many events of each account Jess knows of, from now to 12 months ahead."""
    return await count_ahead(session, datetime.now(UTC))
