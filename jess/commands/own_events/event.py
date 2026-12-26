"""
An effect on an event of yours (D119): what each of them reads, declares and writes. `actions` has the ones there are.

An event with guests is another action, with rules and a card of its own: `for_target` picks it from the guests Google
names now.
"""

from abc import abstractmethod
from datetime import UTC, datetime
from typing import ClassVar
from uuid import UUID
from zoneinfo import ZoneInfo

from jess.commands.calendars.writes import WritableCalendar
from jess.commands.decisions.templates import Fact
from jess.commands.effects.actions import (
    Declared,
    Doing,
    Effect,
    EffectFailedError,
    TargetState,
    YourEvent,
)
from jess.commands.own_events.finding import Part
from jess.commands.own_events.making import Written, read_yours, record, write_once
from jess.commands.own_events.saying import guest_facts, named, span, state_of
from jess.providers.calendars import CalendarProvider
from jess.providers.writing import EventContent
from shared.calendar_contract import EventChange, event_target
from shared.secrets_contract import Connection
from shared.sign_in_contract import Provider

_PARTS: dict[Part, str] = {"this_date": "This date only", "whole_series": "The whole series"}
_MOST_FACTS = 12


class OwnEvent(Effect):
    """An event of yours, by the provider's ids, as code found it: a model gave its id in Jess and the new values alone."""

    provider: ClassVar[Provider | None] = Provider.GOOGLE
    # The same with guests; None: it has none, or this is it
    with_guests: ClassVar[type[OwnEvent] | None] = None
    # The same without: its guests may be removed after your yes
    without_guests: ClassVar[type[OwnEvent] | None] = None
    connection: Connection
    space_id: UUID
    calendar: WritableCalendar
    # Your time zone, for the card
    zone: str
    # Its title when it was asked for
    name: str

    @property
    def _zone(self) -> ZoneInfo:
        return ZoneInfo(self.zone)

    @abstractmethod
    def change(self) -> EventChange:
        """All that is written, as `secrets` compares it with the request."""

    @abstractmethod
    def _done(self) -> str:
        """For Activity: "Moved "Dentist" to Thu 24/12, 16:00"."""

    def for_checker(self, target: TargetState | None) -> list[Fact]:  # noqa: ARG002
        change, found = self.change(), list[Fact]()
        if change.deletes:
            found.append(Fact(label="Deleted", value="The whole event"))
        if change.starts is not None and change.ends is not None:
            found.append(Fact(label="New time", value=span(change.starts, change.ends, self._zone)))
        for label, new in (("title", change.title), ("place", change.place), ("description", change.description)):
            if new is not None:
                found.append(Fact(label=f"New {label}", value="Written by the assistant" if new else "None"))
        return found

    def _text(self) -> str | None:
        """The words a run wrote that its guests get."""
        change = self.change()
        return "\n".join(each for each in (change.title, change.place, change.description) if each) or None


class ExistingEvent(OwnEvent):
    event_id: str
    # Of a repeating one
    part: Part | None = None
    # Its title is your own words, as the calendars' copy says
    named_by_you: bool = False

    async def read_target(self, doing: Doing) -> TargetState | None:
        _, kept, content = await read_yours(doing, self.calendar, self.event_id)
        self._check(content)
        return state_of(kept, content, self._zone)

    def _check(self, content: EventContent) -> None:
        """Raises `EffectFailedError` when it can't be made on the event as it is."""

    def for_target(self, target: TargetState | None) -> Effect:
        if target is None:
            return self
        twin = self.with_guests if target.recipients else self.without_guests
        return self if twin is None else twin.model_validate(self.model_dump())

    def declare(self, target: TargetState | None) -> Declared:
        guests = target.recipients if target else ()
        return Declared(
            connection=self.connection,
            space_id=self.space_id,
            target=event_target(self.calendar.ref.name, self.event_id),
            recipients=guests,
            text=self._text() if guests else None,
            changes=YourEvent(
                calendar_id=self.calendar.external_id,
                event_id=self.event_id,
                title=self.name if self.named_by_you else None,
            ),
            reaches_others=bool(guests),
            undoable=not guests,
            event=self.change(),
        )

    def facts(self, target: TargetState | None) -> list[Fact]:
        said = target.facts if target else {}
        found = [Fact(label="Event", value=said.get("Event", named(self.name))), *self._news(said)]
        if self.part is not None:
            found.append(Fact(label="Repeats", value=_PARTS[self.part]))
        guests = target.recipients if target else ()
        return [*found, *guest_facts(guests, _MOST_FACTS - len(found) - 1)]

    def for_checker(self, target: TargetState | None) -> list[Fact]:
        event = named(self.name) if self.named_by_you else "Its title may be someone else's words"
        found = [Fact(label="Event", value=event)]
        if target is not None and "When" in target.facts:
            found.append(Fact(label="When it is now", value=target.facts["When"]))
        if self.part is not None:
            found.append(Fact(label="Repeats", value=_PARTS[self.part]))
        return [*found, *super().for_checker(target)]

    @abstractmethod
    def _news(self, said: dict[str, str]) -> list[Fact]:
        """What changes, from the event as it is said now."""

    async def perform(self, doing: Doing) -> None:
        started = datetime.now(UTC)
        provider, kept, before = await read_yours(doing, self.calendar, self.event_id)
        if kept.etag != doing.version:
            words = "The event changed meanwhile, so I left it as it is"
            raise EffectFailedError(words)
        after, told = self._after(before), bool(kept.guests)
        written = Written(
            self.calendar, self.event_id, before, after, kept.etag, self._done(), self.space_id, told=told
        )
        etag = await write_once(provider, written, lambda: self._send(provider, kept.etag, tell_guests=told))
        await record(doing, written, etag, started)

    def _after(self, before: EventContent) -> EventContent | None:
        change = self.change()
        said = {"title": change.title, "description": change.description, "place": change.place}
        values = before.model_dump() | {name: value for name, value in said.items() if value is not None}
        if change.starts is not None and change.ends is not None:
            values |= {"starts_at": change.starts.at, "starts_on": change.starts.on}
            values |= {"ends_at": change.ends.at, "ends_on": change.ends.on}
        return EventContent.model_validate(values)

    async def _send(self, provider: CalendarProvider, etag: str, *, tell_guests: bool) -> str | None:
        where = self.calendar.ref, self.event_id
        return await provider.change_own_event(*where, etag, self.change(), tell_guests=tell_guests)
