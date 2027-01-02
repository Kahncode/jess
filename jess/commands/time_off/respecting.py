"""
Which public holidays count (features §7b, D209): a calendar of them, a holiday of one for every year, or one date.

Each says what is to be, so the same again changes nothing, and each is undone as any change of yours.
"""

from datetime import date
from typing import Annotated, Self
from uuid import uuid7

from pydantic import BaseModel, StringConstraints
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as upsert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import zone_or_utc
from jess.commands.layer import Actor, Command, CommandError, Done, NotFoundError, execute
from jess.commands.series import clock
from jess.commands.time_off.holidays import SHARED, read_holidays
from jess.db.calendar_models import CalendarEventRow
from jess.db.connection_models import CalendarRow
from jess.db.time_off_models import HolidayCalendar, HolidayLeftOut, HolidayWorked
from jess.db.user import require_user

type CalendarId = Annotated[str, StringConstraints(min_length=1, max_length=1024)]
type HolidayName = Annotated[str, StringConstraints(min_length=1, max_length=1024)]


class NoSuchHolidayCalendarError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such public holidays calendar in your accounts")


class NoSuchHolidayError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such holiday in this calendar")


class NotAHolidayError(CommandError):
    code = "not_a_holiday"

    def __init__(self) -> None:
        super().__init__("No public holiday that counts is on that day")


class HolidayView(BaseModel):
    """`next_on`: its next date the calendar has, None when none is ahead."""

    name: str
    next_on: date | None
    left_out: bool


class HolidayCalendarView(BaseModel):
    calendar_id: str
    name: str
    is_on: bool
    # By their next date
    holidays: list[HolidayView]


class HolidaysView(BaseModel):
    calendars: list[HolidayCalendarView]
    # The dates from today on that you work although they are a holiday
    worked: list[date]


async def holidays_respected(session: AsyncSession) -> HolidaysView:
    """Every public holidays calendar of your accounts, once each, with its holidays ahead and those you left out."""
    today = clock.now().astimezone(await zone_or_utc(session)).date()
    off = set((await session.execute(select(HolidayCalendar.calendar_id).where(~HolidayCalendar.is_on))).scalars())
    worked = select(HolidayWorked.day).where(HolidayWorked.day >= today).order_by(HolidayWorked.day)
    found = [
        HolidayCalendarView(
            calendar_id=calendar_id,
            name=name,
            is_on=calendar_id not in off,
            holidays=await _holidays_of(session, calendar_id, today),
        )
        for calendar_id, name in await _calendars(session)
    ]
    return HolidaysView(calendars=found, worked=list((await session.execute(worked)).scalars()))


async def _calendars(session: AsyncSession) -> list[tuple[str, str]]:
    row = CalendarRow
    query = (
        select(row.external_id, func.min(row.name))
        .where(row.external_id.endswith(SHARED, autoescape=True))
        .group_by(row.external_id)
        .order_by(func.min(row.name), row.external_id)
    )
    return [(calendar_id, name) for calendar_id, name in await session.execute(query)]


async def _holidays_of(session: AsyncSession, calendar_id: str, today: date) -> list[HolidayView]:
    event, out = CalendarEventRow, HolidayLeftOut
    left_out = (await session.execute(select(out.name).where(out.calendar_id == calendar_id))).scalars()
    names = {name.lower(): name for name in left_out}
    ahead = (
        select(event.title, func.min(event.starts_on))
        .join(CalendarRow, CalendarRow.id == event.calendar_id)
        .where(CalendarRow.external_id == calendar_id, event.ends_on > today, event.title != "")
        .group_by(event.title)
        .order_by(func.min(event.starts_on), event.title)
    )
    found = [
        HolidayView(name=name, next_on=next_on, left_out=name.lower() in names)
        for name, next_on in await session.execute(ahead)
    ]
    shown = {each.name.lower() for each in found}
    # Left out, with no date ahead: to take back all the same
    found += [HolidayView(name=names[each], next_on=None, left_out=True) for each in sorted(names.keys() - shown)]
    return found


async def _check_calendar(session: AsyncSession, calendar_id: str) -> None:
    if calendar_id not in {each for each, _ in await _calendars(session)}:
        raise NoSuchHolidayCalendarError


class SetHolidayCalendar(Command[None]):
    """Whether the holidays of this calendar are days off work."""

    command = "holidays.set_calendar"
    calendar_id: CalendarId
    is_on: bool

    async def apply(self, session: AsyncSession) -> Done[None]:
        await _check_calendar(session, self.calendar_id)
        row = HolidayCalendar
        known = select(row.is_on).where(row.calendar_id == self.calendar_id).with_for_update()
        before = (await session.execute(known)).scalar_one_or_none()
        if before is None and not self.is_on:
            ids = {"id": uuid7(), "user_id": await require_user(session), "calendar_id": self.calendar_id}
            await session.execute(insert(row).values(**ids, is_on=False))
        elif before is not None and before != self.is_on:
            await session.execute(update(row).where(row.calendar_id == self.calendar_id).values(is_on=self.is_on))
        names = dict(await _calendars(session))
        does = "are days off work" if self.is_on else "are working days"
        return Done(f'The holidays of "{names[self.calendar_id]}" {does}', None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(calendar_id=await _example_calendar(session), is_on=False)


class LeaveHolidayOut(Command[None]):
    """Whether you work on this holiday, every year: by its name, so next year's too."""

    command = "holidays.leave_out"
    calendar_id: CalendarId
    name: HolidayName
    left_out: bool = True

    async def apply(self, session: AsyncSession) -> Done[None]:
        await _check_calendar(session, self.calendar_id)
        event, out = CalendarEventRow, HolidayLeftOut
        same = out.calendar_id == self.calendar_id, func.lower(out.name) == func.lower(self.name)
        if not self.left_out:
            await session.execute(delete(out).where(*same))
            return Done(f'"{self.name}" is a day off work again', None)
        there = (
            select(event.title)
            .join(CalendarRow, CalendarRow.id == event.calendar_id)
            .where(CalendarRow.external_id == self.calendar_id, func.lower(event.title) == func.lower(self.name))
            .limit(1)
        )
        if (title := (await session.execute(there)).scalar_one_or_none()) is None:
            raise NoSuchHolidayError
        if (await session.execute(select(out.id).where(*same))).first() is None:
            ids = {"id": uuid7(), "user_id": await require_user(session), "calendar_id": self.calendar_id}
            await session.execute(upsert(out).values(**ids, name=title).on_conflict_do_nothing())
        return Done(f'You work on "{title}", every year', None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(calendar_id=await _example_calendar(session), name="New Year's Day")


class WorkOnHoliday(Command[None]):
    """Whether you work on this date although it is a holiday. That date alone."""

    command = "holidays.work"
    day: date
    works: bool = True

    async def apply(self, session: AsyncSession) -> Done[None]:
        row, said = HolidayWorked, f"{self.day.day} {self.day:%B %Y}"
        if not self.works:
            await session.execute(delete(row).where(row.day == self.day))
            return Done(f"The holiday of {said} is a day off work again", None)
        if (await session.execute(select(row.id).where(row.day == self.day))).first() is None:
            if not await read_holidays(session, self.day, self.day):
                raise NotAHolidayError
            ids = {"id": uuid7(), "user_id": await require_user(session)}
            await session.execute(upsert(row).values(**ids, day=self.day).on_conflict_do_nothing())
        return Done(f"You work on {said}, a public holiday", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        await _example_calendar(session)
        return cls(day=date(2027, 1, 1))


async def _example_calendar(session: AsyncSession) -> str:
    """A public holidays calendar with one holiday, as a sync would have copied it."""
    from jess.commands.connections.commands import SaveCalendars  # noqa: PLC0415 - for the example alone
    from jess.providers.calendars import Calendar, Role  # noqa: PLC0415 - as above

    saved = await SaveCalendars.example(session)
    calendar_id = f"{saved.connection_id}{SHARED}"
    shared = Calendar(external_id=calendar_id, name="Holidays", color=None, role=Role.READER, main=False)
    read = saved.read.model_copy(update={"calendars": (*saved.read.calendars, shared)})
    await execute(session, saved.model_copy(update={"read": read}), actor=Actor.JESS)
    row = (await session.execute(select(CalendarRow).where(CalendarRow.external_id == calendar_id))).scalar_one()
    words = {"title": "New Year's Day", "description": "", "place": "", "kind": "normal", "status": "confirmed"}
    days = {"starts_on": date(2027, 1, 1), "ends_on": date(2027, 1, 2), "busy": False}
    ids = {"id": uuid7(), "user_id": row.user_id, "calendar_id": row.id, "external_id": "new-year", "etag": "1"}
    await session.execute(insert(CalendarEventRow).values(**ids, **words, **days, made_by_jess=False))
    return calendar_id
