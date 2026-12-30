"""
What Jess does to your own events (D119): create, move, change, cancel.

Without guests, an event is only yours, and what was done can be undone. With guests, Google emails them, so each has a
twin for that.
"""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.templates import Fact
from jess.commands.effects.actions import (
    Declared,
    Doing,
    EffectFailedError,
    TargetState,
    register_effect,
)
from jess.commands.effects.limits import Limit
from jess.commands.own_events.event import ExistingEvent, OwnEvent
from jess.commands.own_events.making import Written, provider_of, record, write_once
from jess.commands.own_events.saying import lines, moment, named, span
from jess.db.models import Connection
from jess.providers.calendars import CalendarProvider
from jess.providers.events import DESCRIPTION_LENGTH
from jess.providers.registry import day_page
from jess.providers.writing import EventContent
from shared.calendar_contract import EventChange, EventTime, OwnEventAction, event_target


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

    def unsure(self) -> str:
        return f"I can't tell if {named(self.name)} was created"

    async def page(self, session: AsyncSession) -> str | None:
        """The day it would be on: the event may not be there."""
        day = self.starts.on or (self.starts.at.astimezone(self._zone).date() if self.starts.at else None)
        query = select(Connection.name).where(Connection.account_id == self.calendar.account_id)
        address = (await session.execute(query)).scalar_one_or_none()
        return (
            None if self.provider is None or day is None or address is None else day_page(self.provider, day, address)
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
        guests = self.change().adds_guests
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
        what = self.calendar, event_id, None, after, None, self._done(), self.space_id
        written = Written(*what, told=bool(guests), adds_guests=guests)
        etag = await write_once(
            provider, written, lambda: provider.create_event(self.calendar.ref, event_id, after, guests=guests)
        )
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

    def unsure(self) -> str:
        return f"I can't tell if {named(self.name)} moved"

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


MoveEventWithGuests.without_guests = MoveEvent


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

    def unsure(self) -> str:
        return f"I can't tell if {named(self.name)} changed"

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


ChangeEventWithGuests.without_guests = ChangeEvent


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

    def unsure(self) -> str:
        return f"I can't tell if {named(self.name)} was canceled"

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


CancelEventWithGuests.without_guests = CancelEvent
