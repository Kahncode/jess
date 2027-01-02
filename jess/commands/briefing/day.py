"""The first thing of a day, when to leave for it, and what doesn't fit in it (features §10)."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.briefing.evening import wrapped_day
from jess.commands.calendars.views import CalendarEventView
from jess.commands.day.views import DayTask, DayView, read_day
from jess.commands.injection.origins import outside_items
from jess.commands.planning.offer_words import length_words
from jess.commands.research.routine import held_by_a_limit
from jess.commands.routines.kinds import NoSettings, PartKind, PartRow, RowLink, register_part
from jess.commands.routines.words import counted
from jess.commands.time_off.about import spaces_of
from jess.commands.time_off.away import off_now
from jess.commands.travel.views import TripView
from jess.commands.zones import zone_or_utc
from jess.providers.events import Reply


@dataclass(frozen=True)
class _Thing:
    title: str
    starts_at: datetime
    ends_at: datetime
    link: RowLink
    untrusted: bool


def appointments(day: DayView) -> list[CalendarEventView]:
    """Those at times you didn't decline, once each: a calendar two accounts share is in the copy twice."""
    found = {
        (each.title, each.starts_at, each.ends_at): each
        for each in day.events
        if each.starts_on is None and each.busy and not each.made_by_jess and each.reply is not Reply.DECLINED
    }
    return list(found.values())


def _things(day: DayView, outside: set[UUID]) -> list[_Thing]:
    """What the day has at times and isn't done, in order."""
    events = [
        _Thing(each.title, each.starts_at, each.ends_at, RowLink(to="event", id=str(each.id)), each.untrusted)
        for each in appointments(day)
    ]
    tasks = [
        _Thing(each.title, each.starts_at, each.ends_at, _item(each.item_id), each.item_id in outside)
        for each in _open(day.tasks)
        if each.starts_at and each.ends_at
    ]
    return sorted([*events, *tasks], key=lambda each: (each.starts_at, each.ends_at, each.link.id))


def _open(tasks: Sequence[DayTask]) -> list[DayTask]:
    return [each for each in tasks if not each.done]


def _item(item_id: UUID) -> RowLink:
    return RowLink(to="item", id=str(item_id))


def _first(things: Sequence[_Thing], tasks: Sequence[DayTask], outside: set[UUID]) -> list[PartRow]:
    if things:
        one = things[0]
        first = PartRow(text=one.title, untrusted=one.untrusted, note="First", link=one.link)
        return [first.model_copy(update={"at": one.starts_at, "ends_at": one.ends_at})]
    timeless = next((each for each in tasks if each.starts_at is None), None)
    if timeless is None:
        return []
    untrusted = timeless.item_id in outside
    return [PartRow(text=timeless.title, untrusted=untrusted, note="At any time", link=_item(timeless.item_id))]


def _leaving(trips: Sequence[TripView], day: DayView, after: datetime) -> list[PartRow]:
    """The first trip to come, and those that can't be made in time."""
    titles = {each.id: each.title for each in day.events}
    first = next((each for each in trips if each.starts_at and each.starts_at >= after), None)
    rows = []
    for each in trips:
        if (each is not first and each.in_time) or each.starts_at is None or each.starts_at < after:
            continue
        # Where to, or what for: both may be someone else's words
        what = titles.get(each.event_id) if each.event_id else None
        link = RowLink(to="event", id=str(each.event_id)) if each.event_id else None
        note = "Leave" if each.in_time else "You can't be there in time. Leave"
        rows.append(
            PartRow(text=what or each.destination or "Home", untrusted=True, note=note, at=each.starts_at, link=link)
        )
    return rows


def _conflicts(things: Sequence[_Thing]) -> list[PartRow]:
    """Each two that overlap, as the later one starts: a long one may overlap several."""
    return [
        PartRow(
            text=f"“{one.title}” and “{other.title}” are at the same time",
            untrusted=one.untrusted or other.untrusted,
            at=other.starts_at,
            link=other.link,
        )
        for index, other in enumerate(things)
        for one in things[:index]
        if other.starts_at < one.ends_at
    ]


def _unread(day: DayView) -> list[PartRow]:
    # A calendar's name is its owner's
    return [
        PartRow(text=f"I can't read the calendar “{each.name}”, so something may be missing here", untrusted=True)
        for each in day.calendars
        if each.problem is not None
    ]


async def _without_off(session: AsyncSession, day: DayView, now: datetime) -> DayView:
    """What is of a space that is off now isn't said, nor counted (tech §3.11)."""
    if not (off := await off_now(session, now)):
        return day
    accounts = {each.connection_id for each in day.calendars}
    ids = {each.item_id for each in day.tasks} | {each.id for each in day.events} | accounts
    hidden = {each for each, space_id in (await spaces_of(session, ids)).items() if space_id in off}
    tasks = [each for each in day.tasks if each.item_id not in hidden]
    blocks = {each.id for each in day.tasks} - {each.id for each in tasks}
    return day.model_copy(
        update={
            "tasks": tasks,
            "events": [each for each in day.events if each.id not in hidden],
            "calendars": [each for each in day.calendars if each.connection_id not in hidden],
            "trips": [each for each in day.trips if each.event_id not in hidden and each.block_id not in blocks],
        }
    )


async def _day(
    session: AsyncSession, day_on: date, zone: ZoneInfo, now: datetime
) -> tuple[DayView, list[_Thing], set[UUID]]:
    """What is still to come of it."""
    day = await _without_off(session, await read_day(session, day_on, zone), now)
    outside = await outside_items(session, {each.item_id for each in day.tasks})
    return day, [each for each in _things(day, outside) if each.ends_at > now], outside


async def your_day(session: AsyncSession, _: NoSettings, now: datetime) -> list[PartRow]:
    zone = await zone_or_utc(session)
    day, things, outside = await _day(session, now.astimezone(zone).date(), zone, now)
    tasks = _open(day.tasks)
    rows = _first(things, tasks, outside) + _leaving(day.trips, day, now) + _conflicts(things) + _unread(day)
    if tasks:
        said = f"{counted(len(tasks), ('task', 'tasks'))} planned"
        if day.free is not None:
            left = sum(
                (each.ends_at - max(each.starts_at, now) for each in day.free if each.ends_at > now), timedelta()
            )
            said += f", {length_words(int(left.total_seconds()) // 60)} to spare"
        rows.append(PartRow(text=f"{said[:1].upper()}{said[1:]}", untrusted=False))
    return rows


async def tomorrow(session: AsyncSession, _: NoSettings, now: datetime) -> list[PartRow]:
    wrapped, zone = await wrapped_day(session, now)
    day_on = wrapped + timedelta(days=1)
    day, things, outside = await _day(session, day_on, zone, now)
    limited = await held_by_a_limit(session, day_on, zone)
    return _first(things, _open(day.tasks), outside) + _leaving(day.trips, day, now)[:1] + limited + _unread(day)


DAY = register_part(
    PartKind("brief.day", "Your day", NoSettings, your_day, about="The first thing in it, when to leave, and conflicts")
)
TOMORROW = register_part(
    PartKind("wrap.tomorrow", "Tomorrow", NoSettings, tomorrow, about="The first thing, and when to leave for it")
)
