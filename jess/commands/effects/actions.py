"""
What an effect is: an action with typed arguments, which declares whom it touches, and how it is made.

Everything the decision reads is in `Declared`, which the effect's own code derives from its arguments and from what its
target says now. No field of it is a model's to fill in.
"""

import hashlib
import json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from typing import Any, ClassVar, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.templates import Fact, PlainText
from jess.commands.effects.emails import EmailTold, FrozenData, ThreadRef
from jess.commands.effects.limits import Limit
from jess.commands.layer import CommandError
from jess.commands.secrets.client import SecretsClient
from jess.jobs import Work
from shared.calendar_contract import EventChange
from shared.drive_contract import FileChange
from shared.effect_contract import ActionName, Address, Target
from shared.mail_contract import MailChange, MailSend
from shared.reply_contract import AutoReply
from shared.secrets_contract import Connection
from shared.sign_in_contract import Provider
from shared.tool_use import ToolUse

# The connection of the actions that go through no account
OWN = "jess"


class EffectFailedError(CommandError):
    """The service refused it, so it wasn't made. Its words go in Activity: never the service's own."""

    code = "effect_failed"


class Recipient(FrozenData):
    address: Address
    name: PlainText | None = None

    def __str__(self) -> str:
        # A name alone may be anyone's
        return f"{self.name} ({self.address})" if self.name else self.address


class TargetState(FrozenData):
    """What an effect is about, as it is now: a new version each time it changes, and what a card says of it."""

    version: PlainText
    # By label: "When", "Thu 24 Dec, 10:00"
    facts: dict[PlainText, PlainText] = Field(default_factory=dict)
    # Who hears of a change to it: an event's guests
    recipients: tuple[Recipient, ...] = ()
    # Of a draft
    email: EmailTold | None = None
    # Of a file: others see it, and what becomes of it
    others_see: bool = False
    reply: AutoReply | None = None  # The automatic reply of a mailbox


class YourEvent(FrozenData):
    """An event of yours an effect changes: whoever it reaches has it already. By the provider's ids."""

    calendar_id: str
    event_id: str
    # As you named it, before the change; None: someone else may have
    title: str | None


class Answering(FrozenData):
    """The message a reply is to: who it says wrote it, and where it asks for the answer."""

    sender: Address
    reply_to: Address


class Declared(FrozenData):
    connection: Connection
    space_id: UUID
    # What it acts on, or what it makes, by a name that stays when the same is worded again: a no is about it
    target: Target
    # What its card and a no are about, when one target may be several questions. None: the target
    matter: Target | None = None
    recipients: tuple[Recipient, ...] = ()
    # Free text a run wrote that goes with it: the confidentiality check asks what that run had read
    text: str | None = None
    changes: YourEvent | None = None
    # Of a reply, from the headers of the message it answers
    answering: Answering | None = None
    # The thread an email goes in: it belongs to the people in it, and to the projects linked to it
    thread: ThreadRef | None = None
    files: tuple[str, ...] = ()  # The names of those that go with it
    # Whom it is for, when no address says so: a text you send yourself
    person_id: UUID | None = None
    reaches_others: bool  # Also when code can't name whom, as for a public link
    undoable: bool
    # You always see it first, whatever your rules say, and this is its no: "Wait a week"
    asks: PlainText | None = None
    # To an event of yours: each value the request may write, which `secrets` compares with it
    event: EventChange | None = None
    # To where emails are: the change the request makes, compared in the same way
    mail: MailChange | None = None
    # The email it sends, compared in the same way
    send: MailSend | None = None
    # The automatic reply as it leaves it, compared in the same way
    reply: AutoReply | None = None
    # What it changes of a file, compared in the same way
    file: FileChange | None = None
    # The tool of a connected server it uses, compared in the same way
    tool: ToolUse | None = None
    # In place of one: all those a yes lets out, each once (`Grant.uses`). Each request names its own
    uses: tuple[ToolUse, ...] = ()

    @model_validator(mode="after")
    def _recipients_are_others(self) -> Self:
        if self.recipients and not self.reaches_others:
            msg = "An effect with a recipient reaches someone else"
            raise ValueError(msg)
        return self


@dataclass(frozen=True)
class Doing:
    """What an effect is made with. Everything outside goes through `client`, whose writes `secrets` checks."""

    # Its run's own, when a run makes it
    work: Work
    client: SecretsClient
    user_id: UUID
    # The idempotency key, for a service that takes one
    key: str
    # The version of the target it was allowed for: a write names it when the service can refuse another
    version: str | None = None


class Effect(BaseModel, ABC):
    """An action outside Jess. Its fields are its arguments, as stored: a card's yes makes exactly this."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    # Stored: never rename it
    action: ClassVar[ActionName]
    # Whose connections have it; None: it goes through no account
    provider: ClassVar[Provider | None]
    limit: ClassVar[Limit] = Limit.NONE
    # Settings lists it with `does`. Off: it is one of many it stands for, each with a name of its own (`rule_action`)
    listed: ClassVar[bool] = True
    # After "Don't ask again to": "move events"
    does: ClassVar[str]
    # The same before a recipient's name, "email", when the tick is for that person; None: it is for the space
    does_for: ClassVar[str | None] = None
    # Before an address on the card of a large warning
    goes_to: ClassVar[str] = "This goes to"
    # What you answer when Jess can't tell: "It moved", "It didn't"
    happened: ClassVar[str]
    did_not: ClassVar[str]

    async def read_target(self, doing: Doing) -> TargetState | None:  # noqa: ARG002
        """Read what it acts on. None: it makes something new. `EffectFailedError`: it is gone."""
        return None

    def for_target(self, target: TargetState | None) -> Effect:  # noqa: ARG002
        """The same as its target is now, when that makes it another action: what you allow for one isn't for the other."""
        return self

    def readdressed(self, old: str, new: str) -> Effect | None:  # noqa: ARG002
        """The same, to another address of the person: "Send to the usual address". None: whom it reaches isn't its to say."""
        return None

    @abstractmethod
    def declare(self, target: TargetState | None) -> Declared:
        """Whom it touches, from its arguments and its target."""

    @abstractmethod
    def title(self) -> str:
        """What it does, in a few words: "Move Dentist to Thursday 10:00". Under 200 characters."""

    def unsure(self) -> str:
        """The title of the card when nobody can tell whether it was made. Under 120 characters."""
        return f"I can't tell if this happened: {self.title()}"[:120]

    async def page(self, session: AsyncSession) -> str | None:  # noqa: ARG002
        """Where you see for yourself whether it was made: its page at the service. None: there is none."""
        return None

    @abstractmethod
    def facts(self, target: TargetState | None) -> list[Fact]:
        """What its card says, from the action itself: the real values, every recipient included."""

    @abstractmethod
    def for_checker(self, target: TargetState | None) -> list[Fact]:
        """
        The same for the safety checker, which has the action, the space and the recipients already.

        Exact values alone. Never words of a run or of someone else: say that there are some.
        """

    can_look: ClassVar[bool] = False  # `was_made` can tell, so it is asked before anything is said

    async def was_made(self, doing: Doing, since: datetime) -> bool:  # noqa: ARG002
        """After no answer: whether it is found at the service, begun at `since`. False: it can't be told."""
        return False

    async def declined(self, session: AsyncSession, decision_id: UUID) -> None:
        """What a plain no to this card, or no answer, leaves to do, in the no's own transaction."""

    def rule_action(self) -> str:
        """What the trust rules, the grants and your noes call it."""
        return self.action

    def allows(self) -> str:
        """What the tick allows, after "Don't ask again to"."""
        return self.does

    def quoted(self, target: TargetState | None) -> str | None:
        """The text a yes sends, whole and exact, which its card quotes. None: its facts say it all."""
        told = self.told(target)
        return told.text if told else None

    def told(self, target: TargetState | None) -> EmailTold | None:  # noqa: ARG002
        """The whole message its card shows. None: its facts say it all."""
        return None

    def drafted(self) -> UUID | None:
        """The draft of Jess's it is about, which its card can have changed."""
        return None

    yes_label: ClassVar[str]
    no_label: ClassVar[str]
    # Before "to the usual address": "Send". Needed only with `readdressed`
    sends: ClassVar[str] = "Send"

    @abstractmethod
    async def perform(self, doing: Doing) -> None:
        """Make it, once. `EffectFailedError` when the service refused it; any other error leaves it uncertain."""


EFFECTS: dict[str, type[Effect]] = {}


class UnknownEffectError(CommandError):
    code = "unknown_effect"

    def __init__(self, action: str) -> None:
        super().__init__(f"Jess has no action named {action}")


def register_effect[E: Effect](effect: type[E]) -> type[E]:
    """Register an effect, at import: it can then be asked for, and Settings lists it."""
    if EFFECTS.setdefault(effect.action, effect) is not effect:
        msg = f"Two effects are named {effect.action}"
        raise TypeError(msg)
    return effect


@dataclass(frozen=True)
class OwnAction:
    """Something Jess does by itself in its own data, no effect: allowed in a space, never for a recipient."""

    # After "Jess may": "add tasks from your pictures"
    does: str
    limit: Limit = Limit.NONE
    # The only space it is in. None: every space
    space_id: UUID | None = None
    provider: None = None


OWN_ACTIONS: dict[str, OwnAction] = {}


def allowable() -> dict[str, type[Effect] | OwnAction]:
    """Everything a trust rule can be about, by its action."""
    return {**{name: each for name, each in EFFECTS.items() if each.listed}, **OWN_ACTIONS}


class EffectRef(FrozenData):
    """The exact effect, as a card and the journal keep it."""

    action: ActionName
    arguments: dict[str, Any]

    @classmethod
    def of(cls, effect: Effect) -> Self:
        return cls(action=effect.action, arguments=effect.model_dump(mode="json"))

    def build(self) -> Effect:
        if (effect := EFFECTS.get(self.action)) is None:
            raise UnknownEffectError(self.action)
        return effect.model_validate(self.arguments)

    def digest(self, target: str, version: str | None) -> str:
        whole = [self.action, self.arguments, target, version]
        return hashlib.sha256(json.dumps(whole, sort_keys=True).encode()).hexdigest()
