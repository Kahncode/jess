"""
Kinds of decision card: code registers each, with its template and the command each answer runs.

A card is raised only for a registered kind, and answered only while its kind is still registered: a kind nothing
registered is refused, so no text a model writes can make a card that runs something.

An approval's kind builds the whole card from the real action, the exact command a yes runs (`ApprovalKind`).
"""

from abc import ABC, abstractmethod
from enum import StrEnum
from typing import Any, ClassVar, Literal
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.beside import Beside
from jess.commands.decisions.templates import (
    ApproveAnswer,
    ApprovePayload,
    ChooseAnswer,
    ConfirmAnswer,
    FillInAnswer,
    Template,
)
from jess.commands.decisions.views import Answered, DecisionView
from jess.commands.layer import Command, CommandError, Executed
from jess.commands.secrets.client import SecretsClient
from jess.db.notification_models import NotificationKind

type AnyAnswer = ChooseAnswer | ApproveAnswer | ConfirmAnswer | FillInAnswer


class CardWords(StrEnum):
    """Whose words the cards of a kind hold, with what is beside them (tech §1.3)."""

    # Someone else's, or nobody can tell
    OUTSIDE = "outside"
    # Code's and yours
    OURS = "ours"
    # The same, and those of the items it names
    ITEMS = "items"
    # Those of the run that asked: someone else's once it read any
    RUN = "run"


class DecisionKind(ABC):
    """A kind of question card. `name` is stored with each card: never rename it."""

    name: ClassVar[str]
    template: ClassVar[Template]
    # It stays until what it is about is done, which its own code sees: no answer or dismissal closes it. In the Inbox,
    # it is always under This week
    standing: ClassVar[bool] = False
    # Though standing, the Inbox lists it by its time to decide by, as any other: it is wanted now
    by_time: ClassVar[bool] = False
    # The Inbox lists it under This week, though it has no time to decide by
    this_week: ClassVar[bool] = False
    # Dismissing it is Later: it stays in the Inbox, with no time to decide by, until it is answered
    stays: ClassVar[bool] = False
    # Why its cards may have no time to decide by. None: each is raised with one, or refused (`decisions.raising`)
    undated: ClassVar[str | None] = None
    # Of its times, those Jess sets for itself and no deadline of the world is behind: they wait while what the card is
    # about is off (`jess.commands.decisions.while_off`)
    own_times: ClassVar[tuple[Literal["decide_by", "expires_at"], ...]] = ()
    # Whose words they hold, which taint a chat about one: someone else's until its code says otherwise
    words: ClassVar[CardWords] = CardWords.OUTSIDE
    # The reason its cards may interrupt you for: with a time to decide by, a decision; at once, the others
    notifies: ClassVar[NotificationKind] = NotificationKind.DECISION

    @abstractmethod
    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        """The command the answer runs, in the answer's change set; None when the answer itself is all."""

    async def said(self, session: AsyncSession, card: DecisionView, answer: AnyAnswer) -> str | None:  # noqa: ARG002
        """The line the answer shows, with Undo, in place of its command's summary; None: that summary."""
        return None

    async def held(self, session: AsyncSession, card: DecisionView, answer: AnyAnswer) -> int:  # noqa: ARG002
        """For how many seconds what the answer does waits, while Undo takes it back; 0: it is done at once."""
        return 0

    async def carry_out(
        self,
        session: AsyncSession,  # noqa: ARG002
        client: SecretsClient,  # noqa: ARG002
        card: DecisionView,  # noqa: ARG002
        answer: AnyAnswer,  # noqa: ARG002
    ) -> Executed[Answered] | None:
        """For an answer that writes in your calendars: all of it, card included. None: `command` is enough."""
        return None

    async def beside(self, session: AsyncSession, card: DecisionView) -> Beside | None:  # noqa: ARG002
        """What the Inbox shows beside the card; None: nothing of its kind."""
        return None

    def incident(self, card_id: UUID, material: str) -> str:  # noqa: ARG002
        """For a failure: what is one incident, notified once. A card is one, as long as it stays open."""
        return str(card_id)

    def depends_on(self, matter_key: str) -> str | None:  # noqa: ARG002
        """For a failure: what failed, `routine:<name>` or `connection:<id>`. None: what its kind is about."""
        return None


class ApprovalKind(DecisionKind):
    """
    A kind of approval: a yes runs the action the card was raised with, exactly; a no runs nothing.

    `describe` writes the card from that action: its title, facts and options, never text from a model.
    """

    template = Template.APPROVE
    # Raised by a command of its own, which decides first whether to ask: `decisions.raise_approval` refuses it
    guarded: ClassVar[bool] = False

    @abstractmethod
    def describe(self, action: Command[Any]) -> ApprovePayload: ...

    def describe_for(self, action: Command[Any], about: dict[str, Any] | None) -> ApprovePayload:  # noqa: ARG002
        """The same, for a kind whose card also says why Jess asks, from what code kept with it."""
        return self.describe(action)

    def approved(self, action: Command[Any], card: DecisionView, answer: ApproveAnswer) -> Command[Any]:  # noqa: ARG002
        """What the yes runs: the action as it was asked, for a kind that needs no more of the answer."""
        return action

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:  # noqa: ARG002
        return None


KINDS: dict[str, DecisionKind] = {}


class UnknownKindError(CommandError):
    code = "unknown_kind"

    def __init__(self, name: str) -> None:
        super().__init__(f"No kind of decision card is named {name}")


def register_kind[K: DecisionKind](kind: K) -> K:
    """Register a kind. Registering the same one again does nothing; another of the same name is refused."""
    known = KINDS.get(kind.name)
    if known is not None and type(known) is not type(kind):
        msg = f"Two kinds of decision card are named {kind.name}"
        raise TypeError(msg)
    KINDS.setdefault(kind.name, kind)
    return kind


def get_kind(name: str) -> DecisionKind:
    if (kind := KINDS.get(name)) is None:
        raise UnknownKindError(name)
    return kind
