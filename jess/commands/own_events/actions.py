"""
What Jess does to your own events (D119): create, move, change, cancel.

Without guests, an event is only yours, and what was done can be undone. With guests, Google emails them, so it is
another action, with rules and a card of its own: `for_target` picks it from the guests Google names now.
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
    Limit,
    TargetState,
    register_effect,
)
from jess.commands.own_events.finding import Part
from jess.commands.own_events.making import Written, provider_of, read_yours, record, write_once
from jess.commands.own_events.saying import guest_facts, lines, moment, named, span, state_of
from jess.providers.calendars import CalendarProvider
from jess.providers.events import DESCRIPTION_LENGTH
from jess.providers.writing import EventContent
from shared.calendar_contract import EventChange, EventTime, OwnEventAction, event_target
from shared.secrets_contract import Connection
from shared.sign_in_contract import Provider

_PARTS: dict[Part, str] = {"this_date": "This date only", "whole_series": "The whole series"}
_MOST_FACTS = 12


class OwnEvent(Effect):
    """An event of yours, by the provider's ids, as code found it: a model gave its id in Jess and the new values alone."""

    provider: ClassVar[Provider | None] = Provider.GOOGLE
    # The same with guests; None: it has none, or this is it
    with_guests: ClassVar[type[OwnEvent] | None] = None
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

    def _text(self) -> str | None:
        """The words a run wrote that its guests get."""
        change = self.change()
        return "\n".join(each for each in (change.title, change.place, change.description) if each) or None


class ExistingEvent(OwnEvent):
    event_id: str
    # Of a repeating one
    part: Part | None = None

    async def read_target(self, doing: Doing) -> TargetState | None:
        _, kept, content = await read_yours(doing, self.calendar, self.event_id)
        self._check(content)
        return state_of(kept, content, self._zone)

    def _check(self, content: EventContent) -> None:
        """Raises `EffectFailedError` when it can't be made on the event as it is."""

    def for_target(self, target: TargetState | None) -> Effect:
        if target is None or not target.recipients or self.with_guests is None:
            return self
        return self.with_guests.model_validate(self.model_dump())

    def declare(self, target: TargetState | None) -> Declared:
        guests = target.recipients if target else ()
        return Declared(
            connection=self.connection,
            space_id=self.space_id,
            target=event_target(self.calendar.ref.name, self.event_id),
            recipients=guests,
            text=self._text() if guests else None,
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


@register_effect
class CreateEvent(OwnEvent):
    """An event with no guest. It isn't marked as Jess's: it is yours, and changes as your others do."""

    action = OwnEventAction.CREATE.value
    does = "create events without guests"
    happened, did_not = "It's in my calendar", "It isn't there"
    yes_label, no_label = "Create it", "Don't create"
    calendar_name: str
    description: str = ""
    place: str = ""
    starts: EventTime
    ends: EventTime

    def change(self) -> EventChange:
        return EventChange(
            title=self.name,
            description=self.description,
            place=self.place,
            starts=self.starts,
            ends=self.ends,
            busy=True,
        )

    def declare(self, target: TargetState | None) -> Declared:  # noqa: ARG002 - it makes something new
        return Declared(
            connection=self.connection,
            space_id=self.space_id,
            target=event_target(self.calendar.ref.name, None, self.starts),
            reaches_others=False,
            undoable=True,
            event=self.change(),
        )

    def title(self) -> str:
        return f"Create {named(self.name)} on {moment(self.starts, self._zone)}"

    def _done(self) -> str:
        return f"Created {named(self.name)} on {moment(self.starts, self._zone)}"

    def facts(self, target: TargetState | None) -> list[Fact]:  # noqa: ARG002
        return [
            *lines("Event", self.name),
            Fact(label="When", value=span(self.starts, self.ends, self._zone)),
            *lines("Place", self.place),
            *lines("Description", self.description),
            *lines("Calendar", self.calendar_name),
        ]

    async def perform(self, doing: Doing) -> None:
        started, provider = datetime.now(UTC), await provider_of(doing, self.calendar)
        # Its id at the provider is the effect's own, so it can't be made twice
        event_id = UUID(doing.key).hex
        after = EventContent(
            item_id=None,
            title=self.name,
            description=self.description,
            place=self.place,
            starts_at=self.starts.at,
            ends_at=self.ends.at,
            starts_on=self.starts.on,
            ends_on=self.ends.on,
        )
        written = Written(self.calendar, event_id, None, after, None, self._done(), self.space_id, told=False)
        etag = await write_once(provider, written, lambda: provider.create_event(self.calendar.ref, event_id, after))
        await record(doing, written, etag, started)


@register_effect
class MoveEventWithGuests(ExistingEvent):
    action = OwnEventAction.MOVE_WITH_GUESTS.value
    does = "move events with guests"
    happened, did_not = "It moved", "It didn't"
    yes_label, no_label = "Move it", "Don't move"
    starts: EventTime
    ends: EventTime

    def change(self) -> EventChange:
        return EventChange(starts=self.starts, ends=self.ends)

    def _check(self, content: EventContent) -> None:
        if self._after(content) == content:
            words = "The event is at that time already"
            raise EffectFailedError(words)

    def title(self) -> str:
        return f"Move {named(self.name)} to {moment(self.starts, self._zone)}"

    def _done(self) -> str:
        return f"Moved {named(self.name)} to {moment(self.starts, self._zone)}"

    def _news(self, said: dict[str, str]) -> list[Fact]:
        return [
            Fact(label="From", value=said.get("When", "?")),
            Fact(label="To", value=span(self.starts, self.ends, self._zone)),
        ]


@register_effect
class MoveEvent(MoveEventWithGuests):
    action = OwnEventAction.MOVE.value
    does = "move events without guests"
    with_guests = MoveEventWithGuests


@register_effect
class ChangeEventWithGuests(ExistingEvent):
    """Its words, and its times when they change with them. The times alone are a move, which you may have refused."""

    action = OwnEventAction.CHANGE_WITH_GUESTS.value
    does = "change events with guests"
    happened, did_not = "It changed", "It didn't"
    yes_label, no_label = "Change it", "Don't change"
    # None: left as it is
    new_title: str | None = None
    new_description: str | None = None
    new_place: str | None = None
    starts: EventTime | None = None
    ends: EventTime | None = None

    def change(self) -> EventChange:
        return EventChange(
            title=self.new_title,
            description=self.new_description,
            place=self.new_place,
            starts=self.starts,
            ends=self.ends,
        )

    def _check(self, content: EventContent) -> None:
        after = self._after(content)
        words = ("title", "description", "place")
        if after is not None and all(getattr(after, each) == getattr(content, each) for each in words):
            why = "Its title, description and place say that already. To change its time alone, move it"
            raise EffectFailedError(why)
        if self.new_description is not None and len(content.description) >= DESCRIPTION_LENGTH:
            why = "Its description is longer than I could put back, so I leave it alone"
            raise EffectFailedError(why)

    def title(self) -> str:
        return f"Change {named(self.name)}"

    def _done(self) -> str:
        return f"Changed {named(self.name)}"

    def _news(self, said: dict[str, str]) -> list[Fact]:
        found = [Fact(label="From" if self.starts else "When", value=said.get("When", "?"))]
        if self.starts is not None and self.ends is not None:
            found.append(Fact(label="To", value=span(self.starts, self.ends, self._zone)))
        for label, new in (("title", self.new_title), ("place", self.new_place), ("description", self.new_description)):
            if new is not None:
                found += lines(f"New {label}", new) or [Fact(label=f"New {label}", value="None")]
        return found


@register_effect
class ChangeEvent(ChangeEventWithGuests):
    action = OwnEventAction.CHANGE.value
    does = "change events without guests"
    with_guests = ChangeEventWithGuests


@register_effect
class CancelEventWithGuests(ExistingEvent):
    action = OwnEventAction.CANCEL_WITH_GUESTS.value
    limit = Limit.DELETES
    does = "cancel events with guests"
    happened, did_not = "It's gone", "It's still there"
    yes_label, no_label = "Cancel the event", "Keep it"

    def change(self) -> EventChange:
        return EventChange(deletes=True)

    def _after(self, before: EventContent) -> EventContent | None:  # noqa: ARG002
        return None

    async def _send(self, provider: CalendarProvider, etag: str, *, tell_guests: bool) -> str | None:
        await provider.delete_event(self.calendar.ref, self.event_id, etag, tell_guests=tell_guests)
        return None

    def title(self) -> str:
        return f"Cancel {named(self.name)}"

    def _done(self) -> str:
        return f"Canceled {named(self.name)}"

    def _news(self, said: dict[str, str]) -> list[Fact]:
        return [Fact(label=label, value=said[label]) for label in ("When", "Place") if label in said]


@register_effect
class CancelEvent(CancelEventWithGuests):
    action = OwnEventAction.CANCEL.value
    does = "cancel events without guests"
    with_guests = CancelEventWithGuests
