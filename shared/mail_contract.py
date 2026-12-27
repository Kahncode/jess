"""
Mail, as `jess` and the `secrets` container say it to each other (tech §5.1): its labels, and the send probe (tech §1.5).

And a change to where emails are, or an email sent, which `jess` declares and `secrets` compares with the request.

Nothing here is Google's own: its addresses are in `jess_secrets.google.mail`.
"""

import hashlib
import re
from enum import StrEnum
from typing import Annotated

from pydantic import Field, StringConstraints

from shared.secrets_contract import Data


class MailLabel(StrEnum):
    """The labels that hand a thread to Jess (features §14). Stored: never rename one."""

    # The thread becomes a task
    TASK = "task"
    # Jess owns the thread and drafts its replies
    MANAGE = "manage"
    # Jess watches for a reply
    FOLLOW = "follow"


# What each is called in your mailbox when Jess makes it. You may rename it: Jess finds it again by its id
LABEL_NAMES = {MailLabel.TASK: "Jess", MailLabel.MANAGE: "Jess: manage", MailLabel.FOLLOW: "Jess: follow"}


# Where an email is until it is archived, as Gmail names it
INBOX = "INBOX"
# A label you made. Never one of Gmail's own, such as `TRASH` or `SPAM`
OWN_LABEL = re.compile(r"Label_[A-Za-z0-9_-]{1,100}")
MOST_ORGANIZED = 100


class MailAction(StrEnum):
    """What an effect does to where emails are. Stored: never rename one."""

    ARCHIVE = "mail.archive"
    LABEL = "mail.label"
    # Your undo of either
    PUT_BACK = "mail.put_back"


_EmailId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,128}$")]
_Place = Annotated[str, StringConstraints(pattern=r"^(INBOX|Label_[A-Za-z0-9_-]{1,100})$")]


class MailChange(Data):
    """Emails put in a place and taken out of another, all by one request: the inbox, or a label of yours."""

    ids: Annotated[tuple[_EmailId, ...], Field(min_length=1, max_length=MOST_ORGANIZED)]
    add: Annotated[tuple[_Place, ...], Field(max_length=1)] = ()
    remove: Annotated[tuple[_Place, ...], Field(max_length=1)] = ()

    @property
    def target(self) -> str:
        """What is done to these emails, by a name that stays the same in any order: a no to one label is none to another."""
        said = " ".join([*sorted(self.ids), "+", *self.add, "-", *self.remove])
        return f"emails:{hashlib.sha256(said.encode()).hexdigest()}"

    def reversed(self, ids: tuple[str, ...]) -> MailChange:
        """What puts these of them back."""
        return MailChange(ids=ids, add=self.remove, remove=self.add)


# The action of a send, as an effect and a trust rule name it. Stored: never rename it
SEND_MAIL = "mail.send"
_Digest = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
_SentTo = Annotated[tuple[Annotated[str, StringConstraints(max_length=320)], ...], Field(max_length=100)]


class SentFile(Data):
    name: Annotated[str, StringConstraints(max_length=255)]
    digest: _Digest


class MailSend(Data):
    """One draft sent as it is: whom it goes to, its subject, its text in both forms and its files (`shared.email_content`)."""

    draft: _EmailId
    to: _SentTo = ()
    cc: _SentTo = ()
    bcc: _SentTo = ()
    subject: str
    # Of the text
    text: _Digest
    # Of the HTML form as it is written, when it has one: what most people read
    html: _Digest | None = None
    files: tuple[SentFile, ...] = ()

    @property
    def everyone(self) -> frozenset[str]:
        return frozenset((*self.to, *self.cc, *self.bcc))


class CanSend(StrEnum):
    """Whether an account's token could send mail, whatever the broker lets out. Stored: never rename one."""

    NO = "no"
    YES = "yes"
    # An answer that proves neither
    NOT_VERIFIED = "not_verified"


class SendProbe(Data):
    """What the send probe found. It never sends: neither of its two requests has anything to send."""

    can_send: CanSend
