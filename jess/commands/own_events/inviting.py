"""
Inviting people to your events, and taking them off (D39, tech §5.1): always effects that reach others.

Google emails everyone on the list, so all of them are recipients: those there already, those added, those removed. What
you allow is for these guests, each by name, so it never covers an event with someone else beside them.
"""

from abc import abstractmethod
from typing import Annotated, ClassVar

from pydantic import AfterValidator, Field

from jess.commands.decisions.templates import Fact
from jess.commands.effects.actions import Declared, Doing, EffectFailedError, Recipient, TargetState, register_effect
from jess.commands.own_events.actions import CreateEvent
from jess.commands.own_events.event import ExistingEvent
from jess.commands.own_events.saying import lines, moment, named, people
from shared.calendar_contract import EventChange, OwnEventAction

# At once, so a card can show every address
MOST_INVITED = 20


def _once(guests: tuple[Recipient, ...]) -> tuple[Recipient, ...]:
    return tuple({each.address: each for each in guests}.values())


type Guests = Annotated[tuple[Recipient, ...], Field(min_length=1, max_length=MOST_INVITED), AfterValidator(_once)]


def _addresses(guests: tuple[Recipient, ...]) -> tuple[str, ...]:
    return tuple(sorted(each.address for each in guests))


def _count(guests: tuple[Recipient, ...]) -> str:
    return "1 guest" if len(guests) == 1 else f"{len(guests)} guests"


@register_effect
class CreateEventWithGuests(CreateEvent):
    """An event of yours with its invitation, which Google emails."""

    action = OwnEventAction.CREATE_WITH_GUESTS.value
    does = "create events with guests"
    does_for = "create events with"
    yes_label, no_label = "Create and invite", "Don't create"
    guests: Guests

    def change(self) -> EventChange:
        return super().change().model_copy(update={"adds_guests": _addresses(self.guests)})

    def declare(self, target: TargetState | None) -> Declared:
        others = {"recipients": self.guests, "text": self._text(), "reaches_others": True, "undoable": False}
        return super().declare(target).model_copy(update=others)

    def title(self) -> str:
        return f"Create {named(self.name)} on {moment(self.starts, self._zone)} and invite {_count(self.guests)}"

    def _done(self) -> str:
        return f"Created {named(self.name)} on {moment(self.starts, self._zone)} and invited {_count(self.guests)}"

    def facts(self, target: TargetState | None) -> list[Fact]:
        event, *more = super().facts(target)
        return [event, *people("Google emails", _addresses(self.guests)), *more]


class _GuestList(ExistingEvent):
    # Before the addresses on the card
    says: ClassVar[str]
    guests: Guests

    def declare(self, target: TargetState | None) -> Declared:
        # A name given here only says whom to compare an address with, as one Google has does
        whom = {each.address: each for each in (*self.guests, *(target.recipients if target else ()))}
        others = {"recipients": tuple(whom.values()), "reaches_others": True, "undoable": False}
        return super().declare(target).model_copy(update=others)

    async def read_target(self, doing: Doing) -> TargetState | None:
        target = await super().read_target(doing)
        self._check_guests({each.address for each in (target.recipients if target else ())})
        return target

    def _emailed(self, target: TargetState | None) -> tuple[Recipient, ...]:
        return self.declare(target).recipients

    @abstractmethod
    def _check_guests(self, there: set[str]) -> None:
        """Raises `EffectFailedError` when the list isn't as the effect takes it to be."""

    def facts(self, target: TargetState | None) -> list[Fact]:
        """Whom it is about, in full, then what they get to see, then who else Google emails."""
        whom, (event, *more) = people(self.says, _addresses(self.guests)), super().facts(target)
        return [event, *whom, *more]


@register_effect
class AddGuests(_GuestList):
    action = OwnEventAction.ADD_GUESTS.value
    does = "add guests to events"
    does_for = "add guests to events with"
    happened, did_not = "They're invited", "They aren't"
    yes_label, no_label = "Invite", "Don't invite"
    says = "Invites"

    def change(self) -> EventChange:
        return EventChange(adds_guests=_addresses(self.guests))

    def _check_guests(self, there: set[str]) -> None:
        if not there.isdisjoint(_addresses(self.guests)):
            words = "Some of them are invited already: name only those who aren't"
            raise EffectFailedError(words)

    def unsure(self) -> str:
        return f"I can't tell if {_count(self.guests)} got invited to {named(self.name)}"

    def title(self) -> str:
        return f"Invite {_count(self.guests)} to {named(self.name)}"

    def _done(self) -> str:
        return f"Invited {_count(self.guests)} to {named(self.name)}"

    def _news(self, said: dict[str, str]) -> list[Fact]:
        """They get to read all the event says."""
        found = [Fact(label=label, value=said[label]) for label in ("When", "Place") if label in said]
        return found + lines("Description", said.get("Description", ""))


@register_effect
class RemoveGuests(_GuestList):
    action = OwnEventAction.REMOVE_GUESTS.value
    does = "remove guests from events"
    does_for = "remove guests from events with"
    happened, did_not = "They're off the list", "They're still on it"
    yes_label, no_label = "Remove", "Keep them"
    says = "Removes"

    def change(self) -> EventChange:
        return EventChange(removes_guests=_addresses(self.guests))

    def _check_guests(self, there: set[str]) -> None:
        if not there.issuperset(_addresses(self.guests)):
            words = "Some of them aren't invited: read the event again"
            raise EffectFailedError(words)

    def unsure(self) -> str:
        return f"I can't tell if {_count(self.guests)} left the list of {named(self.name)}"

    def title(self) -> str:
        return f"Remove {_count(self.guests)} from {named(self.name)}"

    def _done(self) -> str:
        return f"Removed {_count(self.guests)} from {named(self.name)}"

    def _news(self, said: dict[str, str]) -> list[Fact]:
        return [Fact(label="When", value=said["When"])] if "When" in said else []
