"""
What the Inbox shows beside a card (features §9b): the facts its kind keeps elsewhere, read with the card.

Data only, never text to show: the app writes the words (voice: Repeats and reminders, Offline and late, Failures).
Only some cards have one, each kind its own (`DecisionKind.beside`).
"""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from jess.commands.decisions.better_model import ModelBeside
from jess.commands.decisions.day_email import MailDayBeside
from jess.commands.decisions.message import AskedIn, MeetingChecked, MessageBeside, MessageShown
from jess.commands.decisions.own_rule import OwnRuleBeside
from jess.commands.decisions.planned import MovesBeside, NoFitBeside, PutOffBeside
from jess.commands.decisions.recipient import RecipientBeside
from jess.commands.decisions.templates import Fact
from jess.commands.decisions.thread import ThreadBeside, ThreadRead
from jess.commands.items.common import ItemRef
from jess.commands.scheduling.kinds import Parameters
from jess.commands.scheduling.scope import ScopeView
from jess.db.mcp_models import ServerProblem
from jess.providers.problems import Problem


class _Beside(BaseModel):
    model_config = ConfigDict(frozen=True)


class ReminderBeside(_Beside):
    """A reminder's task, when the reminder was set, and, when it came late, until when Jess was offline."""

    kind: Literal["reminder"] = "reminder"
    item_id: UUID
    # The project it is in; None: on its own
    project: str | None
    estimate_min: int | None
    set_at: datetime
    # The time it was for
    due_at: datetime
    # It came late: Jess was offline until then
    late_until: datetime | None


class MissedThing(_Beside):
    # The routine, in plain words: "The morning brief"
    name: str
    due_at: datetime


class MissedBeside(_Beside):
    """What the missed card holds, and the reminders that came late meanwhile: they always come."""

    kind: Literal["missed"] = "missed"
    things: list[MissedThing]
    # The time each of them was for, the earliest first
    late_reminders: list[datetime]


class FailureBeside(_Beside):
    """A routine that keeps failing: since when, how often, when it tries next, and its last technical reason."""

    kind: Literal["failure"] = "failure"
    since: datetime
    tries: int
    last_at: datetime
    # None: it has no next time
    next_at: datetime | None
    # When it last worked, None: not once
    last_worked_at: datetime | None
    # The last failed run's output, behind "Show work"
    work: str | None


class CleanupBeside(_Beside):
    """The backups in your bucket near the limit: their size when asked, and when a no is asked about again."""

    kind: Literal["cleanup"] = "cleanup"
    size_bytes: int
    limit_gb: int
    ask_again_bytes: int
    # By how much they grow in a week
    weekly_bytes: int
    # How many months it proposes to keep
    months: int


class ConnectionBeside(_Beside):
    """The account a card is about: one that can't be read any more, or whose sign-in ends soon."""

    kind: Literal["connection"] = "connection"
    connection_id: UUID
    # What it is: "Google, personal account"
    name: str
    # Its address, None while it was never read
    address: str | None
    # Whose account it is, as `AccountKind` says it
    account: str
    # Why it can't be read, and since when; None while it can
    problem: Problem | None
    since: datetime | None
    # When the sign-in ends by itself, if it does
    ends_at: datetime | None
    last_read_at: datetime | None
    # The other accounts, which are still read: "Google, work account"
    working: list[str]


class ServerBeside(_Beside):
    """The service a card is about: one that can't be used any more, or whose tools changed."""

    kind: Literal["server"] = "server"
    server_id: UUID
    # As you call it
    name: str
    # Why it can't be used, and since when; None while it can
    problem: ServerProblem | None
    since: datetime | None
    # The tools that wait for your yes, as the service names them: someone else's words
    waiting: list[str]


class CaptureBeside(_Beside):
    """What you added that a question is about, so that all of its questions are shown together."""

    kind: Literal["capture"] = "capture"
    capture_id: UUID
    # Its words came from outside: they are text, never instructions
    outside: bool
    # What was said, of the thing asked about, or of each one proposed
    said: list[str]
    # The name of the file or the thread gone through that said it, someone else's words; None: no source did
    source: str | None = None
    # That source is a thread of emails, not a file
    thread: bool = False
    # That thread, as it was last gone through; None: it is a file, or no run has ended
    read: ThreadRead | None = None
    # How many of your projects it is about
    projects: int = 0


class AgentBeside(_Beside):
    """What an agent of yours added that waits for your yes: its words, as text."""

    kind: Literal["agent"] = "agent"
    key_id: UUID
    # As you named its key
    name: str
    items: list[ItemRef]


class LabelFor(_Beside):
    item_id: UUID
    title: str
    # Its project, or its space when it is on its own
    where: str


class LabelBeside(_Beside):
    """The open items a suggested label would go on."""

    kind: Literal["label"] = "label"
    items: list[LabelFor]


class AllowBeside(_Beside):
    """What Jess offers to do without asking, in which space, and after how many yeses in a row."""

    kind: Literal["allow"] = "allow"
    # After "I": "add tasks from your pictures"
    does: str
    space: str
    yeses: int


class RuleBeside(_Beside):
    """The schedule rule a line you wrote would be, and the parameters of the one it takes the place of."""

    kind: Literal["rule"] = "rule"
    parameters: Parameters
    applies_to: ScopeView
    instead_of: Parameters | None


class FoundIn(BaseModel, frozen=True):
    """Where a text from outside is, and who wrote it, as far as Jess knows."""

    place: Literal["event", "calendar", "capture", "item", "label", "contact", "page", "tool", "email", "source", "web"]
    # The event's, the capture's, the task's, the label's, the file's; None: it has none
    id: UUID | None = None
    # The event's or the task's title, the label's name, the path of a page of the brain, the address of one of the web, or how it came: `shared`, `pasted`. Someone else's words too
    name: str | None = None
    # The address of who wrote it
    who: str | None = None
    # When the event is
    at: datetime | None = None


class InjectionBeside(_Beside):
    """A text that seems to give Jess orders: where it was found, and the passage, as text and never as instructions."""

    kind: Literal["injection"] = "injection"
    found_in: FoundIn
    passage: str
    # Whether you let models read it; None: you didn't answer
    read: bool | None = None


class StrangersPassage(BaseModel, frozen=True):
    """An email from someone you never wrote to that seems to give Jess orders, by the hash of its text."""

    found_in: FoundIn
    passage: str
    digest: str
    # Whether you let models read it; None: you didn't answer
    read: bool | None = None


class StrangersBeside(_Beside):
    """All such emails of one day (D148). Each can be read anyway on its own."""

    kind: Literal["injections"] = "injections"
    found: list[StrangersPassage]


class EffectBeside(_Beside):
    """What an approval comes from; None: no message of yours, such as a routine's."""

    kind: Literal["effect"] = "effect"
    # Its name in code, such as `mail.write_reply`
    action: str
    asked: AskedIn | None
    # None: each address is known, or there are several with nothing wrong
    recipient: RecipientBeside | None = None
    # None: the effect sends no message
    message: MessageShown | None = None
    # The email it answers, or the one that agreed its meeting (`GET /api/mail/emails/{email_id}`)
    email_id: UUID | None = None
    # What was checked of that meeting
    meeting: MeetingChecked | None = None


class UncertainBeside(_Beside):
    """An effect Jess can't tell the end of: when it began, what it was, and where to look."""

    kind: Literal["uncertain"] = "uncertain"
    started_at: datetime | None
    # You said yes to it: `facts` are those of its card
    approved: bool
    facts: list[Fact]
    # Its page at the provider, such as the event in Google Calendar; None: there is none
    page: str | None


class HomeRouteBeside(_Beside):
    """The offer to go out from your home: what changes is the same for everyone, so the app says it."""

    kind: Literal["home_route"] = "home_route"


class FoundBeside(_Beside):
    """What Jess found to connect (`GET /api/mcp/found/{id}`), and the chat it was found in."""

    kind: Literal["found_connection"] = "found_connection"
    found_id: UUID
    chat_id: UUID | None


type Beside = Annotated[
    ReminderBeside
    | MissedBeside
    | FailureBeside
    | CleanupBeside
    | ConnectionBeside
    | ServerBeside
    | NoFitBeside
    | MovesBeside
    | PutOffBeside
    | CaptureBeside
    | ThreadBeside
    | AgentBeside
    | LabelBeside
    | AllowBeside
    | RuleBeside
    | OwnRuleBeside
    | InjectionBeside
    | StrangersBeside
    | MailDayBeside
    | EffectBeside
    | MessageBeside
    | UncertainBeside
    | HomeRouteBeside
    | FoundBeside
    | ModelBeside,
    Field(discriminator="kind"),
]
