"""How items repeat, and their occurrences one by one (features §3, tech §3.2), each write with undo."""

from datetime import date, time
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel

from jess.api.dependencies import Session
from jess.api.items import REFUSED, run
from jess.api.written import Written
from jess.commands.series.commands import OnSchedule, Repeat, SetRepeat, StopRepeating, times_ahead
from jess.commands.series.occurrences import ChangeOccurrence, MoveOccurrence, SkipOccurrence, Window
from jess.commands.series.views import Coming, OccurrenceView, Repeating

router = APIRouter(tags=["series"])


class RepeatBody(BaseModel):
    repeat: Repeat


class Move(BaseModel):
    due_on: date
    # None: sometime that day
    due_time: time | None = None


@router.put("/items/{item_id}/repeat", responses=REFUSED)
async def set_repeat(session: Session, item_id: UUID, body: RepeatBody) -> Written[Repeating]:
    """Make the item repeat, or change how: its open occurrences still to come are replaced."""
    return await run(session, SetRepeat(item_id=item_id, repeat=body.repeat))


@router.get("/items/{item_id}/repeat/times", responses=REFUSED)
async def read_repeat_times(session: Session, item_id: UUID, schedule: Annotated[OnSchedule, Query()]) -> list[Coming]:
    """The next two times the item would come, on this schedule: fewer when it ends before. Nothing is written."""
    return await times_ahead(session, item_id, schedule)


@router.delete("/items/{item_id}/repeat", responses=REFUSED)
async def stop_repeating(session: Session, item_id: UUID) -> Written[Repeating]:
    """Refused with 409 `not_repeating` when it doesn't repeat."""
    return await run(session, StopRepeating(item_id=item_id))


@router.post("/occurrences/{occurrence_id}/move", responses=REFUSED)
async def move_occurrence(session: Session, occurrence_id: UUID, body: Move) -> Written[OccurrenceView]:
    """Refused with 409 `occurrence_closed` once it is done, missed or skipped."""
    return await run(session, MoveOccurrence(occurrence_id=occurrence_id, due_on=body.due_on, due_time=body.due_time))


@router.post("/occurrences/{occurrence_id}/skip", responses=REFUSED)
async def skip_occurrence(session: Session, occurrence_id: UUID) -> Written[OccurrenceView]:
    return await run(session, SkipOccurrence(occurrence_id=occurrence_id))


@router.put("/occurrences/{occurrence_id}/window", responses=REFUSED)
async def change_occurrence(session: Session, occurrence_id: UUID, body: Window) -> Written[OccurrenceView]:
    """The window replaces the one it had; each time is optional, in order from earliest to latest."""
    return await run(session, ChangeOccurrence(occurrence_id=occurrence_id, window=body))
