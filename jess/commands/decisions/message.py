"""The messages a card shows beside it: the one it is about, and yours that it comes from."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class AskedIn(BaseModel, frozen=True):
    """What you wrote, or an agent of yours, that an approval comes from, and in which chat."""

    chat_id: UUID
    title: str
    text: str
    at: datetime
    # The name of the agent of yours that wrote it, with its key: never you
    agent: str | None = None


class MeetingChecked(BaseModel, frozen=True):
    """What code looked at for a meeting agreed by email, whose event an approval creates."""

    # Whether nothing else takes that time; None: not every calendar could be read. The card closes once its event is there
    free: bool | None
    minutes: int
    # Where the length comes from: the emails or your answer, your last meetings with them, or nothing: an hour
    length_from: Literal["said", "usual", "default"]


class MessageShown(BaseModel, frozen=True):
    """The message a card is about, whole, as plain text: what a yes sends, or the draft as it is in the mailbox."""

    # The draft of Jess's it is, which "Change it" names (`POST /api/mail/drafts/{draft_id}/change`)
    draft_id: UUID | None = None
    to: list[str] = []
    cc: list[str] = []
    bcc: list[str] = []
    subject: str | None = None
    text: str
    # Their names
    files: list[str] = []
    # The account it is in
    account: str | None = None
    # Whom it is for, by name, when no address says so
    person: str | None = None
    # Where it opens: the thread in the mailbox, or the app that sends it with the text filled in
    link: str | None = None


class MessageBeside(BaseModel, frozen=True):
    """A text Jess wrote that you send yourself."""

    kind: Literal["message"] = "message"
    message: MessageShown
    asked: AskedIn | None = None
    # The email it answers (`GET /api/mail/emails/{email_id}`)
    email_id: UUID | None = None
