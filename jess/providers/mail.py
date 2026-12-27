"""
The interface for mail (tech §5.1): what any provider gives, in Jess's own types.

Nothing in Spam or in the trash is ever read: it is as if it weren't there. What an email says is never stored nor
logged: ids, people, subject and date are all that is kept of it (`jess.commands.mail`).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Annotated, Protocol

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from jess.providers.writing import WriteError
from shared.email_content import EmailContent
from shared.mail_contract import MailChange, MailLabel

SUBJECT_LENGTH = 1000
ADDRESS_LENGTH = 320
PERSON_LENGTH = 200
# Of an email read whole, its quoted parts included
TEXT_LENGTH = 200_000
# The most that comes through the broker, encoded
ATTACHMENT_BYTES = 7 * 1024 * 1024
_LINE = r"^[^\x00-\x1f\x7f-\x9f]*$"


class PositionForgottenError(Exception):
    """The provider no longer knows what changed since then: look for the emails by their date."""


class DraftChangedError(WriteError):
    """You changed the draft since Jess wrote it, or sent or deleted it: nothing was written."""


class AttachmentTooLargeError(Exception):
    """More than `ATTACHMENT_BYTES`: nothing was read."""


@dataclass(frozen=True)
class EmailRef:
    external_id: str
    thread_id: str


@dataclass(frozen=True)
class NewMail:
    # The oldest first. One may come twice, in two reads: only its id says that it is the same
    found: tuple[EmailRef, ...]
    # Where the next read starts from
    position: str
    # The threads given the label "Jess" since, by their ids
    labelled: frozenset[str] = frozenset()


@dataclass(frozen=True)
class Person:
    address: str
    # As the sender wrote it
    name: str = ""


@dataclass(frozen=True)
class Headers:
    """All of an email but its text."""

    ref: EmailRef
    at: datetime
    # None: it names nobody, or nobody that can be read
    sender: Person | None
    to: tuple[Person, ...]
    cc: tuple[Person, ...]
    subject: str
    # From this account, as the provider says: never by the address, which anyone can write
    sent: bool
    # An answer to another email, or one passed on: its subject repeats someone else's words
    follows: bool
    # A newsletter or a machine's
    automatic: bool
    # What a reply names it by, with what it itself replied to
    message_id: str = ""
    references: str = ""
    labels: frozenset[MailLabel] = frozenset()
    # Where it asks for the answer, when that isn't who wrote it
    reply_to: Person | None = None

    @property
    def your_subject(self) -> bool:
        """You wrote it, and nobody else (tech §1.3)."""
        return self.sent and not self.follows


@dataclass(frozen=True)
class Passage:
    """Part of an email's text. `yours`: you wrote it. A part you quote is someone else's."""

    text: str
    yours: bool


@dataclass(frozen=True)
class Attachment:
    # Good for a while: the provider gives another at each read
    external_id: str
    name: str
    # Its type as the sender wrote it, such as `application/pdf`
    kind: str
    # In bytes
    size: int


@dataclass(frozen=True)
class Email:
    headers: Headers
    text: tuple[Passage, ...]
    attachments: tuple[Attachment, ...]


@dataclass(frozen=True)
class Thread:
    external_id: str
    # The oldest first, without drafts
    emails: tuple[Email, ...]
    # Those any of its emails has
    labels: frozenset[MailLabel]


Address = Annotated[
    str,
    StringConstraints(
        max_length=ADDRESS_LENGTH, pattern=r"^[^\s\x00-\x1f\x7f-\x9f,;<>\"]+@[^\s\x00-\x1f\x7f-\x9f,;<>\"@]+$"
    ),
]
_Reference = Annotated[str, StringConstraints(max_length=8000, pattern=_LINE)]


class DraftFile(BaseModel):
    """A file that goes with it."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    name: Annotated[str, StringConstraints(min_length=1, max_length=255, pattern=_LINE)]
    kind: Annotated[str, StringConstraints(max_length=100, pattern=r"^[a-z]+/[a-z0-9.+-]+$")]
    content: Annotated[bytes, Field(repr=False)]


class DraftContent(BaseModel):
    """All a draft says, as plain text, and its files."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    to: Annotated[tuple[Address, ...], Field(max_length=100)] = ()
    cc: Annotated[tuple[Address, ...], Field(max_length=100)] = ()
    bcc: Annotated[tuple[Address, ...], Field(max_length=100)] = ()
    subject: Annotated[str, StringConstraints(max_length=SUBJECT_LENGTH, pattern=_LINE)] = ""
    text: Annotated[str, StringConstraints(max_length=TEXT_LENGTH)] = ""
    # The thread it answers, with the `message_id` of the email it replies to and that one's references
    thread_id: str | None = None
    in_reply_to: _Reference = ""
    references: _Reference = ""
    files: Annotated[tuple[DraftFile, ...], Field(max_length=20)] = ()


@dataclass(frozen=True)
class DraftRef:
    external_id: str
    thread_id: str
    # Another one after any change
    version: str


@dataclass(frozen=True)
class Draft:
    ref: DraftRef
    # None: it holds what Jess couldn't write again as it is, such as an address of another form
    content: DraftContent | None
    # As it would leave: what is approved and sent. None: it can't be read with certainty, so it is never sent
    email: EmailContent | None
    raw: bytes = field(repr=False)


class MailProvider(Protocol):
    async def position(self) -> str:
        """Where the mailbox is now, to read what is new from there on. Every method raises a `ProviderError`."""
        ...

    async def read_new(self, position: str) -> NewMail:
        """What arrived or was sent since. Raises `PositionForgottenError` too."""
        ...

    async def list_since(self, at: datetime) -> tuple[EmailRef, ...]:
        """Every email that arrived or was sent since, the oldest first."""
        ...

    async def list_sent(self, before: datetime, since: datetime | None, at_most: int) -> tuple[EmailRef, ...]:
        """What you sent before then, to the second, the newest first. `since`: not older."""
        ...

    async def labelled(self, label: MailLabel) -> tuple[EmailRef, ...]:
        """Every email with this label of Jess's. A later one in the same thread hasn't it."""
        ...

    async def is_automatic(self, address: str) -> bool:
        """Whether it is a list's, or all it wrote you lately is a newsletter or a machine's. `address`: a plain one."""
        ...

    async def search(self, text: str, at_most: int) -> tuple[Headers, ...]:
        """What the provider's own search finds, the newest first."""
        ...

    # None below: there is no such email, or it is in Spam or in the trash

    async def read_headers(self, email_id: str) -> Headers | None: ...

    async def read_email(self, email_id: str) -> Email | None: ...

    async def read_thread(self, thread_id: str) -> Thread | None: ...

    async def read_attachment(self, email_id: str, attachment: Attachment) -> bytes | None:
        """Raises `AttachmentTooLargeError` too."""
        ...

    async def ready_labels(self, known: Mapping[MailLabel, str]) -> dict[MailLabel, str]:
        """The id of each of Jess's labels: the one known, if it is still there, or one of its name, or a new one."""
        ...

    async def own_labels(self) -> dict[str, str]:
        """The labels you made, by id, with their names: neither the provider's own nor Jess's."""
        ...

    async def places(self, email_ids: Sequence[str]) -> dict[str, frozenset[str]]:
        """Where each email is: `INBOX`, and the ids of its labels. One that may not be read isn't there."""
        ...

    async def organize(self, change: MailChange) -> None:
        """Move emails, all in one write. Raises a `WriteError` too; an `UnreachableError` may have moved them."""
        ...

    async def read_draft(self, draft_id: str) -> Draft | None:
        """None: you sent or deleted it."""
        ...

    async def create_draft(self, content: DraftContent) -> DraftRef:
        """After an `UnreachableError` it may have been made all the same."""
        ...

    async def change_draft(self, draft_id: str, version: str, content: DraftContent) -> DraftRef:
        """Give it this content, if this is still its version. Raises a `WriteError` otherwise."""
        ...

    async def delete_draft(self, draft_id: str, version: str) -> None:
        """Delete it, if this is still its version. Raises a `WriteError` otherwise."""
        ...

    async def send(self, draft: Draft, raw: bytes) -> EmailRef:
        """
        Send what this draft says, if this is still its version. The draft stays: delete it. Raises a `WriteError` too.

        `raw`: the draft's own, or the same to another address. After an `UnreachableError` it may have been sent.
        """
        ...
