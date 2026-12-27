"""
What Jess made of each email (tech §5.1, D144): never its text.

- `sorted_emails`: one row for each email that was sorted, which is why none is sorted twice. No command writes it.
- `mail_corrections`: whether one matters, when you said so. Kept with who wrote it and its subject, to learn from.
"""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, Text, Uuid
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

SORTED_CHECKS = {
    "outcome": "outcome IN ('sorted', 'held_back', 'unreadable', 'gone')",
    "needs_you": "(outcome = 'sorted') = (needs_you IS NOT NULL)",
    "calls_for": "calls_for <@ ARRAY['reply', 'task', 'meeting', 'arrived']",
    "digest": "(outcome = 'held_back') = (digest IS NOT NULL) AND digest ~ '^[0-9a-f]{64}$'",
    "label": "length(label) BETWEEN 1 AND 255",
}
CORRECTION_CHECKS = {
    "sender": "length(sender) BETWEEN 1 AND 320 AND length(sender_name) <= 200",
    "subject": "length(subject) <= 1000",
}


class SortedEmail(Base):
    __tablename__ = "sorted_emails"
    __table_args__ = tuple(CheckConstraint(check, name=name) for name, check in SORTED_CHECKS.items())

    email_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("emails.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # `held_back`: it seemed to give Jess orders. `unreadable`: no model gave a valid answer. `gone`: deleted, or in Spam
    outcome: Mapped[str] = mapped_column(Text)
    # As Jess sorted it: your correction, if any, wins
    needs_you: Mapped[bool | None] = mapped_column(Boolean)
    calls_for: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    # Of an automatic answer: the day whoever is away is back, as it says
    back_on: Mapped[date | None] = mapped_column(Date)
    # Where Jess would put it: out of the inbox, and under one of your labels, by the provider's id
    archive: Mapped[bool] = mapped_column(Boolean, server_default="false")
    label: Mapped[str | None] = mapped_column(Text)
    # When each was asked, or done
    archive_asked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    label_asked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # When a reply was asked about, or begun, and the run that writes it
    reply_asked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reply_run_id: Mapped[UUID | None] = mapped_column(Uuid, index=True)
    # Of the text that was held back: your answer to its card is about it
    digest: Mapped[str | None] = mapped_column(Text)
    # What was found in its thread
    capture_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("captures.id", ondelete="SET NULL"), index=True)
    sorted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class MailCorrection(Base):
    __tablename__ = "mail_corrections"
    __table_args__ = tuple(CheckConstraint(check, name=name) for name, check in CORRECTION_CHECKS.items())

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    connection_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("connections.id"), index=True)
    # No key: undoing the removal of an account brings its corrections back, and not its emails
    email_id: Mapped[UUID] = mapped_column(Uuid, unique=True)
    matters: Mapped[bool] = mapped_column(Boolean)
    sender: Mapped[str | None] = mapped_column(Text)
    sender_name: Mapped[str] = mapped_column(Text)
    subject: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
