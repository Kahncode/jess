"""`/api/days/{day}`: one day as Today shows it, by the midnights of where you are, and adding a task to it."""

from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query

from jess.api.dependencies import Session
from jess.api.items import REFUSED, run
from jess.api.written import Written
from jess.commands.day.commands import AddToDay, Day
from jess.commands.day.views import DayView, read_day
from jess.commands.items.common import ItemView
from jess.commands.items.create import NewItem
from jess.commands.settings import TimeZone

router = APIRouter(prefix="/days/{day}", tags=["plan"])


@router.get("")
async def get_day(
    session: Session, day: Day, zone: Annotated[TimeZone, Query(description="Where you are: Europe/Paris")]
) -> DayView:
    """What touches the day: the tasks planned, those finished early included, your events, and the trips."""
    return await read_day(session, day, ZoneInfo(zone))


@router.post("/tasks", responses=REFUSED)
async def add_task(session: Session, day: Day, body: NewItem) -> Written[ItemView]:
    """A new item, planned on the day with no time, in the same change set."""
    return await run(session, AddToDay(day=day, **body.model_dump(exclude_unset=True)))
