"""
Your mail, as little of it as Jess keeps (tech §5.1): never an email's text, nor an attachment.

They follow the provider, so no command writes them, and no undo touches them:

- `mailboxes`: where the reading of each account's mail is, and whether its token could send.
- `mail_labels`: the provider's id of each of Jess's labels, so one you renamed is found again.
- `emails`: each email Jess found: its ids, people, subject and date.
- `mail_drafts`: the drafts Jess wrote, each with the version it wrote last, and what it says until it is sent.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    PrimaryKeyConstraint,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column
from jess.db.connection_models import READ_PROBLEMS

MAILBOX_CHECKS = {
    "failures": "failures >= 0",
    "problem": READ_PROBLEMS,
    "can_send": "can_send IN ('no', 'yes', 'not_verified')",
    "position": "length(position) BETWEEN 1 AND 100 AND (position IS NULL) = (complete_at IS NULL)",
}
LABEL_CHECKS = {
    "label": "label IN ('task', 'manage', 'follow')",
    "external_id": "length(external_id) BETWEEN 1 AND 255",
}
EMAIL_CHECKS = {
    "ids": "length(external_id) BETWEEN 1 AND 255 AND length(thread_id) BETWEEN 1 AND 255",
    "sender": "length(sender) BETWEEN 1 AND 320 AND length(sender_name) <= 200",
    "subject": "length(subject) <= 1000",
}
DRAFT_CHECKS = {
    "ids": "length(external_id) BETWEEN 1 AND 255 AND length(thread_id) BETWEEN 1 AND 255",
    "state": "state IN ('open', 'sending', 'sent')",
}


def _checks(checks: dict[str, str]) -> tuple[CheckConstraint, ...]:
    return tuple(CheckConstraint(check, name=name) for name, check in checks.items())


def _connection() -> ForeignKey:
    return ForeignKey("connections.id", ondelete="CASCADE")


class Mailbox(Base):
    __tablename__ = "mailboxes"
    __table_args__ = _checks(MAILBOX_CHECKS)

    connection_id: Mapped[UUID] = mapped_column(Uuid, _connection(), primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # The provider's: what is new since then is still to be read. None: never read yet
    position: Mapped[str | None] = mapped_column(Text)
    # When the last read that found everything began
    complete_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Reads that failed in a row: each waits longer for the next
    failures: Mapped[int] = mapped_column(Integer)
    # What stopped the last read. It is the mail's alone: the calendars may work
    problem: Mapped[str | None] = mapped_column(Text)
    # What the send probe found (tech §1.5), None until it ran
    can_send: Mapped[str | None] = mapped_column(Text)
    # The last run that sorted its emails: one at a time
    sorting_run_id: Mapped[UUID | None] = mapped_column(Uuid)
    # The last run that looked at what you sent
    asking_run_id: Mapped[UUID | None] = mapped_column(Uuid)


class MailLabelRow(Base):
    __tablename__ = "mail_labels"
    __table_args__ = (*_checks(LABEL_CHECKS), PrimaryKeyConstraint("connection_id", "label"))

    connection_id: Mapped[UUID] = mapped_column(Uuid, _connection())
    label: Mapped[str] = mapped_column(Text)
    user_id: Mapped[UUID] = user_id_column()
    external_id: Mapped[str] = mapped_column(Text)


class EmailRow(Base):
    __tablename__ = "emails"
    __table_args__ = (
        *_checks(EMAIL_CHECKS),
        # Found once, however often it is read
        UniqueConstraint("connection_id", "external_id"),
        Index("ix_emails_connection_id_thread_id", "connection_id", "thread_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    connection_id: Mapped[UUID] = mapped_column(Uuid, _connection())
    external_id: Mapped[str] = mapped_column(Text)
    thread_id: Mapped[str] = mapped_column(Text)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    # An address, None when the email names nobody
    sender: Mapped[str | None] = mapped_column(Text)
    sender_name: Mapped[str] = mapped_column(Text)
    to_addresses: Mapped[list[str]] = mapped_column(ARRAY(Text))
    cc_addresses: Mapped[list[str]] = mapped_column(ARRAY(Text))
    subject: Mapped[str] = mapped_column(Text)
    # From this account
    sent: Mapped[bool] = mapped_column(Boolean)
    # A newsletter or a machine's
    automatic: Mapped[bool] = mapped_column(Boolean, server_default="false")
    # Its subject and names may hold someone else's words (tech §1.3)
    untrusted: Mapped[bool] = mapped_column(Boolean, server_default="true")
    # You sent it, and wait for an answer (D143). None: not looked at
    asks: Mapped[bool | None] = mapped_column(Boolean)
    created_at: Mapped[datetime] = created_at_column()


class MailDraftRow(Base):
    __tablename__ = "mail_drafts"
    __table_args__ = (*_checks(DRAFT_CHECKS), UniqueConstraint("connection_id", "external_id"))

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    connection_id: Mapped[UUID] = mapped_column(Uuid, _connection())
    external_id: Mapped[str] = mapped_column(Text)
    thread_id: Mapped[str] = mapped_column(Text)
    # The one Jess wrote last: another one in the mailbox is your edit
    version: Mapped[str] = mapped_column(Text)
    # The run that wrote it last, whose sources its text may use, and the chat it was asked in
    run_id: Mapped[UUID | None] = mapped_column(Uuid)
    chat_id: Mapped[UUID | None] = mapped_column(Uuid)
    # The email it answers. None: it is a new one
    email_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("emails.id", ondelete="SET NULL"), index=True)
    # The part of your page it was written by, and Jess's own text: what you change in it is learned from
    part_id: Mapped[UUID | None] = mapped_column(Uuid)
    wrote: Mapped[str] = mapped_column(Text, server_default="")
    # The version its card shows, and what that one says (`EmailTold`). Shown only: what is sent is read again
    seen_version: Mapped[str | None] = mapped_column(Text)
    shown: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    # `sending`: by the effect named beside it, whose end may not be known yet
    state: Mapped[str] = mapped_column(Text, server_default="open")
    # It asks again after an email nobody answered
    chase: Mapped[bool] = mapped_column(Boolean, server_default="false")
    effect_id: Mapped[UUID | None] = mapped_column(Uuid)
    # The email it became, when Jess sent it
    sent_id: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
