"""The tool that gives three free times for a meeting (features §14), for the words of a reply. Code alone finds them."""

import asyncio
from datetime import date, datetime, timedelta
from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from jess.commands.calendars.days import zone_or_utc
from jess.commands.free_times.finding import Fit, find_times
from jess.commands.free_times.gathering import Around, Meeting, gather_around
from jess.commands.free_times.offers import note_offer
from jess.commands.people.naming import NotLinked, everyone, linked
from jess.commands.planning.fresh import refresh
from jess.commands.planning.own_answers import answered
from jess.commands.planning.result import Refusal, RefusedError
from jess.commands.scheduling.parts import NamedPerson, Unmet
from jess.outside.sources import Whose, declare
from jess.tools.people import PersonName
from jess.tools.registry import NOT_SUB_RUNS, Call, Result, tool

_TWO_WEEKS, _LONGEST = timedelta(days=14), timedelta(days=31)


class MeetingWanted(BaseModel):
    """
    Whom it is with, by their names as the user said them or by their ids, how long it lasts, and in which space.

    `place`: the address the user goes to; left out for a call. `first` and `last`: the days it may be on, at most 31.
    """

    model_config = ConfigDict(extra="forbid")
    space_id: UUID
    minutes: Annotated[int, Field(ge=5, le=720)]
    people: Annotated[tuple[PersonName, ...], Field(max_length=20)] = ()
    person_ids: Annotated[tuple[UUID, ...], Field(max_length=20)] = ()
    place: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)] | None = None
    # Left out: from tomorrow, for two weeks
    first: date | None = None
    last: date | None = None

    @model_validator(mode="after")
    def _in_order(self) -> Self:
        if self.first and self.last and not timedelta(0) <= self.last - self.first < _LONGEST:
            msg = "The last day comes after the first, within 31 days"
            raise ValueError(msg)
        return self


class FreeTime(BaseModel):
    """In the user's time zone."""

    starts_at: datetime
    ends_at: datetime
    # It goes over a limit or a break the user wants when possible
    over_a_wish: bool


class FreeTimes(BaseModel):
    """
    Up to three. None is held in the calendar.

    None with `not_linked`: ask who each is. None with `refusal`: a calendar can't be read, so nothing is known to be free.
    None with `unmet`: whose hours never meet the user's then.
    """

    times: list[FreeTime] = []
    zone: str
    # Those whose hours aren't known, so they limited nothing
    hours_not_known: list[NamedPerson] = []
    # A place was given, and how long it takes to get there isn't known, or it is near home: no travel was counted
    without_travel: bool = False
    not_linked: list[NotLinked] = []
    unmet: Unmet | None = None
    refusal: Refusal | None = None


declare(FreeTimes, Whose.YOURS, "zone")
declare(Unmet, Whose.YOURS)


@tool(
    "calendar_free_times",
    "Find up to three times the user is free for a meeting, to offer in a message: within their hours and rules, the"
    " hours of those it is with, and the time to get there. Offer exactly these, never another. Nothing is held in the"
    " calendar; if one is taken before they answer, the user is told.",
    MeetingWanted,
    answers=FreeTimes,
    given_to=NOT_SUB_RUNS,
)
async def free_times(call: Call, wanted: MeetingWanted) -> Result:
    now = call.clock()
    async with call.transaction() as session:
        zone, known = await zone_or_utc(session), await everyone(session)
    found, not_linked = linked(wanted.people, known)
    by_id = {each.id: each for each in known}
    not_linked += [NotLinked(name=str(each), may_be=[]) for each in wanted.person_ids if each not in by_id]
    if not_linked:
        return Result("Not sure who it is with", FreeTimes(zone=zone.key, not_linked=not_linked))
    people = tuple(by_id[each] for each in dict.fromkeys((*found, *wanted.person_ids)))
    first = max(wanted.first or now.astimezone(zone).date() + timedelta(days=1), now.astimezone(zone).date())
    last = max(first, wanted.last or first + _TWO_WEEKS - timedelta(days=1))
    meeting = Meeting(wanted.minutes, wanted.space_id, first, min(last, first + _LONGEST), people, wanted.place)
    try:
        await refresh(call.work, call.held.client, now)
        around = await answered(call.work, lambda: _around(call, meeting, now), for_chat=call.held.chat_id is not None)
    except RefusedError as error:
        return Result("Couldn't tell what is free", FreeTimes(zone=zone.key, refusal=error.refusal))
    fits = await asyncio.to_thread(find_times, around)
    if fits and people:
        async with call.transaction() as session:
            await note_offer(session, [each.id for each in people], [each.span for each in fits], now)
    return Result(f"Found {len(fits)} free times", _said(around, meeting, fits))


async def _around(call: Call, meeting: Meeting, now: datetime) -> Around:
    async with call.transaction() as session:
        return await gather_around(session, call.held.client, meeting, now)


def _said(around: Around, meeting: Meeting, fits: list[Fit]) -> FreeTimes:
    zone, (task,) = around.gathered.horizon.zone, around.gathered.week.tasks
    return FreeTimes(
        times=[
            FreeTime(
                starts_at=fit.span.starts_at.astimezone(zone),
                ends_at=fit.span.ends_at.astimezone(zone),
                over_a_wish=fit.over_a_wish,
            )
            for fit in fits
        ],
        zone=zone.key,
        hours_not_known=[each for each in meeting.people if each.id not in around.with_hours],
        without_travel=meeting.place is not None and not (task.travel_there or task.travel_back),
        unmet=None if fits else around.gathered.unmet.get(around.meeting_id),
    )
