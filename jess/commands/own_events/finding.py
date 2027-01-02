"""Which of your events a run means, by its id in the calendars' copy, and when a whole series moves to."""

from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.writes import WritableCalendar
from jess.commands.connections.views import vault_name
from jess.commands.effects.your_words import titled_by_you
from jess.commands.layer import CommandError, NotFoundError
from jess.commands.zones import YourClock, zone_or_utc
from jess.db.calendar_models import CalendarEventRow
from jess.db.connection_models import CalendarRow, Connection
from jess.providers.calendars import Role
from jess.providers.writing import EventContent
from shared.calendar_contract import EventTime

# Of a repeating event: the one date, or all of them
type Part = Literal["this_date", "whole_series"]


class EventNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such event in the calendars: read them again")


class CalendarNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such calendar: read the calendars for their ids")


class NotYourCalendarError(CommandError):
    code = "not_your_calendar"

    def __init__(self) -> None:
        super().__init__("The user doesn't own this calendar, so its events can't be changed")


class SayWhichError(CommandError):
    code = "say_which"

    def __init__(self) -> None:
        super().__init__("This event repeats: say whether it is this date or the whole series. Ask if it isn't clear")


class OtherDayError(CommandError):
    code = "other_day"

    def __init__(self) -> None:
        super().__init__("A whole series can change its time of day and its length only, not its day")


@dataclass(frozen=True)
class Found:
    """A calendar of yours, and an event in it, as last read."""

    connection: str
    space_id: UUID
    calendar: WritableCalendar
    calendar_name: str
    zone: ZoneInfo
    event: CalendarEventRow | None = None
    # Its title is your own words
    named_by_you: bool = False

    @property
    def yours(self) -> CalendarEventRow:
        assert self.event is not None  # noqa: S101 - what `find_event` gives
        return self.event

    def zone_at(self, moment: datetime | None) -> str:
        """Of the clock you read a moment on, for a card: a trip's or home's. None, a whole day: the one now."""
        zone = self.zone.at(moment) if moment is not None and isinstance(self.zone, YourClock) else self.zone
        return zone.key

    def id_of(self, part: Part | None) -> str:
        """The provider's id of what is changed. Raises `SayWhichError`."""
        event = self.yours
        if event.series_id is None:
            return event.external_id
        if part is None:
            raise SayWhichError
        return event.series_id if part == "whole_series" else event.external_id


async def find_calendar(session: AsyncSession, calendar_id: UUID) -> Found:
    query = (
        select(CalendarRow, Connection)
        .join(Connection, Connection.id == CalendarRow.connection_id)
        .where(CalendarRow.id == calendar_id)
        .execution_options(populate_existing=True)
    )
    if (row := (await session.execute(query)).one_or_none()) is None:
        raise CalendarNotFoundError
    calendar, connection = row
    if calendar.role != Role.OWNER or connection.account_id is None:
        raise NotYourCalendarError
    where = WritableCalendar(connection.account_id, calendar.external_id, calendar.main, yours=True)
    zone = await zone_or_utc(session)
    return Found(vault_name(connection), connection.space_id, where, calendar.name, zone)


async def find_main_calendar(session: AsyncSession, connection_id: UUID) -> Found:
    """The account's own. Raises as `find_calendar` does."""
    main = select(CalendarRow.id).where(CalendarRow.connection_id == connection_id, CalendarRow.main)
    if (calendar_id := (await session.execute(main)).scalar_one_or_none()) is None:
        raise CalendarNotFoundError
    return await find_calendar(session, calendar_id)


async def find_event(session: AsyncSession, event_id: UUID) -> Found:
    query = select(CalendarEventRow).where(CalendarEventRow.id == event_id).execution_options(populate_existing=True)
    if (event := (await session.execute(query)).scalar_one_or_none()) is None:
        raise EventNotFoundError
    found = await find_calendar(session, event.calendar_id)
    return replace(found, event=event, named_by_you=event.id in await titled_by_you(session, [event]))


def times_of_series(
    date: CalendarEventRow, first: EventContent, starts: EventTime, ends: EventTime, zone: ZoneInfo
) -> tuple[EventTime, EventTime]:
    """
    When the first date of a series is to be, for this date of it to be then: at the same clock time all year.

    `zone`: whose clocks the series follows. Raises `OtherDayError` for another day, which its repetition wouldn't follow.
    """
    if starts.on is not None and ends.on is not None and first.starts_on is not None:
        if starts.on != date.starts_on:
            raise OtherDayError
        return EventTime(on=first.starts_on), EventTime(on=first.starts_on + (ends.on - starts.on))
    if starts.at is None or ends.at is None or first.starts_at is None or date.starts_at is None:
        raise OtherDayError
    local = starts.at.astimezone(zone)
    if local.date() != date.starts_at.astimezone(zone).date():
        raise OtherDayError
    at = datetime.combine(first.starts_at.astimezone(zone).date(), local.time(), zone).astimezone(UTC)
    return EventTime(at=at), EventTime(at=at + (ends.at - starts.at))
