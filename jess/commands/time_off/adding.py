"""
Time off you ask for (features §7b, D119, D206): an event of yours without guests, and what ties it to the space.

An out of office where the account has it, which declines nobody, else an ordinary event on whole days. Undoing the turn
deletes the event and ends the time off.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from functools import partial
from typing import Any, Self
from uuid import UUID, uuid7

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import starts
from jess.commands.decisions.templates import Fact
from jess.commands.effects.actions import Declared, Doing, EffectFailedError, TargetState, register_effect
from jess.commands.layer import Actor, Done, NotFoundError, execute
from jess.commands.own_events.actions import CreateEvent
from jess.commands.own_events.finding import Found, find_calendar
from jess.commands.own_events.making import Written, provider_of, record, write_once
from jess.commands.own_events.recording import RecordEventChange
from jess.commands.own_events.saying import lines, named, span
from jess.commands.spaces import CreateSpace
from jess.commands.time_off.rows import NoSuchSpaceError, When, tie
from jess.db.connection_models import CalendarRow, Connection
from jess.db.models import Space
from jess.providers.calendars import Role
from jess.providers.writing import EventContent, WriteRefusedError
from shared.calendar_contract import EventChange, EventTime, OwnEventAction

# What the effect says when the account has no such event: nothing was written, so an ordinary one may be
NO_OUT_OF_OFFICE = "This Google account takes no out of office from me, so an ordinary event is needed"


class NoCalendarForItError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No Google account is connected whose calendar could hold it")


class RecordTimeOff(RecordEventChange):
    """The event that was just written, and the time off it says."""

    command = "time_off.record"
    space_id: UUID  # pyright: ignore[reportGeneralTypeIssues, reportIncompatibleVariableOverride]
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    starts_on: date | None = None
    ends_on: date | None = None
    description: str = ""

    async def apply(self, session: AsyncSession) -> Done[None]:
        when = When(self.starts_at, self.ends_at, self.starts_on, self.ends_on)
        await tie(session, (self.space_id,), self.calendar_id, self.event_id, when, self.description)
        return await self._write(session)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        space = (await execute(session, CreateSpace(name="Example"), actor=Actor.YOU)).value
        said = {"effect_id": uuid7(), "calendar_id": "alex@example.com", "event_id": "away", "space_id": space.id}
        days = {"starts_on": date(2027, 2, 3), "ends_on": date(2027, 2, 11)}
        return cls.model_validate(said | days | {"summary": "Off in Example"})


@register_effect
class CreateTimeOff(CreateEvent):
    """`space_id`: the space that is off, which may not be the account's."""

    action = OwnEventAction.CREATE_TIME_OFF.value
    does = "add time off to your calendar"
    yes_label, no_label = "Take it off", "Don't add it"
    # The space's name, for the card
    space: str
    out_of_office: bool
    # What is fine meanwhile, in your words: kept in Jess, not in the event
    words: str = ""

    def change(self) -> EventChange:
        return super().change().model_copy(update={"out_of_office": self.out_of_office})

    def declare(self, target: TargetState | None) -> Declared:
        """Spaces may share a calendar: each is asked about, and declined, by itself."""
        declared = super().declare(target)
        return declared.model_copy(update={"matter": f"{declared.target}/{self.space_id}"})

    def title(self) -> str:
        return f"Take {span(self.starts, self.ends, self._zone)} off in {named(self.space)}"

    def _done(self) -> str:
        return f"Off in {named(self.space)}: {span(self.starts, self.ends, self._zone)}"

    def facts(self, target: TargetState | None) -> list[Fact]:
        kind = "Out of office. It declines no meeting" if self.out_of_office else "An ordinary event"
        off = [*lines("Off in", self.space), Fact(label="Kind", value=kind)]
        return [*off, *super().facts(target), *lines("What is fine", self.words)]

    async def perform(self, doing: Doing) -> None:
        started, provider = datetime.now(UTC), await provider_of(doing, self.calendar)
        # Its id at the provider is the effect's own, so it can't be made twice
        event_id = UUID(doing.key).hex
        when = {
            "starts_at": self.starts.at,
            "ends_at": self.ends.at,
            "starts_on": self.starts.on,
            "ends_on": self.ends.on,
        }
        after = EventContent.model_validate({"item_id": None, "title": self.name} | when)
        written = Written(self.calendar, event_id, None, after, None, self._done(), space_id=self.space_id, told=False)

        async def send() -> str:
            try:
                return await provider.create_event(self.calendar.ref, event_id, after, out_of_office=self.out_of_office)
            except WriteRefusedError:
                if not self.out_of_office:
                    raise
                raise EffectFailedError(NO_OUT_OF_OFFICE) from None

        etag = await write_once(provider, written, send)
        await record(doing, written, etag, started, partial(RecordTimeOff, **when, description=self.words))


@dataclass(frozen=True)
class _Place:
    space: str
    found: Found
    # Its account is of the space, and for work: a personal one has no out of office at Google
    may_be_out_of_office: bool


@dataclass(frozen=True)
class Asked:
    """`after`: the day after the last one."""

    first: date
    after: date
    title: str
    words: str


def time_off(asked: Asked, space_id: UUID, place: _Place, *, out_of_office: bool) -> CreateTimeOff:
    found = place.found
    times: dict[str, Any] = {"starts": EventTime(on=asked.first), "ends": EventTime(on=asked.after)}
    if out_of_office:
        at = [starts(day, found.zone) for day in (asked.first, asked.after)]
        times = {"starts": EventTime(at=at[0]), "ends": EventTime(at=at[1])}
    return CreateTimeOff(
        connection=found.connection,
        space_id=space_id,
        calendar=found.calendar,
        calendar_name=found.calendar_name,
        zone=found.zone_at(starts(asked.first, found.zone)),
        name=asked.title,
        space=place.space,
        out_of_office=out_of_office,
        words=asked.words,
        **times,
    )


async def find_places(session: AsyncSession, space_ids: Sequence[UUID]) -> dict[UUID, _Place]:
    """
    For each space, the main calendar its time off goes in: of an account of its own, for work first, else of another.

    Raises `NoSuchSpaceError`, and `NoCalendarForItError` without any account.
    """
    names = dict((await session.execute(select(Space.id, Space.name).where(Space.id.in_(space_ids)))).all())
    if names.keys() != set(space_ids):
        raise NoSuchSpaceError
    query = (
        select(CalendarRow.id, Connection.space_id, Connection.kind)
        .join(Connection, Connection.id == CalendarRow.connection_id)
        .where(CalendarRow.main, CalendarRow.role == Role.OWNER, Connection.account_id.is_not(None))
        .order_by(Connection.id)
    )
    mains = (await session.execute(query)).all()
    if not mains:
        raise NoCalendarForItError
    places = {}
    for space_id in space_ids:
        own = [each for each in mains if each.space_id == space_id]
        # An ordinary event is at home in a personal calendar
        chosen = min(own or mains, key=lambda each: (each.kind == "work") != bool(own))
        places[space_id] = _Place(
            names[space_id], await find_calendar(session, chosen.id), bool(own) and chosen.kind == "work"
        )
    return places
