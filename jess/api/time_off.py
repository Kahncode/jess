"""`/api/time-off`: the public holidays that count as days off work (features §7b): by calendar, by name, and by date."""

from datetime import date
from http import HTTPStatus
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from jess.api.dependencies import Session
from jess.api.items import run
from jess.api.written import Written
from jess.commands.time_off.respecting import (
    CalendarId,
    HolidayName,
    HolidaysView,
    LeaveHolidayOut,
    SetHolidayCalendar,
    WorkOnHoliday,
    holidays_respected,
)

_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.NOT_FOUND: {"description": "No such public holidays calendar, or no such holiday in it"},
}
_NO_HOLIDAY: dict[int | str, dict[str, Any]] = {
    HTTPStatus.CONFLICT: {"description": "`not_a_holiday`: no public holiday that counts is on that day"},
}
router = APIRouter(prefix="/time-off/holidays", tags=["plan"])


class CalendarCounts(BaseModel):
    model_config = ConfigDict(extra="forbid")
    calendar_id: CalendarId
    is_on: bool


class HolidayCounts(BaseModel):
    model_config = ConfigDict(extra="forbid")
    calendar_id: CalendarId
    name: HolidayName
    # You work on it, every year
    left_out: bool


class DayWorked(BaseModel):
    model_config = ConfigDict(extra="forbid")
    works: bool


@router.get("")
async def get_holidays(session: Session) -> HolidaysView:
    """The public holidays calendars of your accounts, and what you said of them. One counts until you turn it off."""
    return await holidays_respected(session)


@router.put("/calendars", responses=_REFUSED)
async def set_calendar(session: Session, body: CalendarCounts) -> Written[HolidaysView]:
    """Whether the holidays of a calendar are days off work."""
    done = await run(session, SetHolidayCalendar(calendar_id=body.calendar_id, is_on=body.is_on))
    return done.showing(await holidays_respected(session))


@router.put("/names", responses=_REFUSED)
async def set_holiday(session: Session, body: HolidayCounts) -> Written[HolidaysView]:
    """Whether you work on a holiday, every year."""
    left = LeaveHolidayOut(calendar_id=body.calendar_id, name=body.name, left_out=body.left_out)
    done = await run(session, left)
    return done.showing(await holidays_respected(session))


@router.put("/days/{day}", responses=_NO_HOLIDAY)
async def set_day(session: Session, day: date, body: DayWorked) -> Written[HolidaysView]:
    """Whether you work on one date that is a holiday, that date alone."""
    done = await run(session, WorkOnHoliday(day=day, works=body.works))
    return done.showing(await holidays_respected(session))
