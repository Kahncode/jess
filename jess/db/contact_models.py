"""
When you were in touch with whom (tech §2.2; features §16c), and how it is known.

- `contacts_made`: one row per email sent or received and per meeting that ended, for each address of someone you know.
  It follows your mail and calendars, so no command writes it. A person's history is that of their known addresses:
  joining two people, or undoing it, moves none of it.
- `people_lookbacks`: how far the reading of what you sent has come, for each account.
- `keep_in_touch`: the rhythm you chose for a person, and the last follow-up it gave.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    Uuid,
    false,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, user_id_column
from jess.db.connection_models import READ_PROBLEMS

CONTACT_CHECKS = {
    "address": "address = lower(address) AND length(address) BETWEEN 1 AND 320",
    "direction": (
        "CASE channel WHEN 'email' THEN direction IN ('sent', 'received') ELSE direction = 'met' END"
        " AND channel IN ('email', 'meeting')"
    ),
    "link": (
        "CASE channel WHEN 'email' THEN num_nonnulls(thread_id, email_id) = 2"
        " AND num_nonnulls(calendar_id, event_id, meeting) = 0"
        " ELSE num_nonnulls(thread_id, email_id) = 0 AND num_nonnulls(calendar_id, event_id, meeting) = 3 END"
    ),
}
LOOKBACK_CHECKS = {
    "counts": "emails >= 0 AND people >= 0 AND failures >= 0",
    "reached": "reached_at <= started_at",
    "problem": READ_PROBLEMS,
}


class ContactMade(Base):
    __tablename__ = "contacts_made"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in CONTACT_CHECKS.items()),
        UniqueConstraint("address", "account_id", "email_id"),
        # One meeting in several calendars is one
        UniqueConstraint("address", "meeting", "at"),
        Index("ix_contacts_made_address_at", "address", "at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    channel: Mapped[str] = mapped_column(Text)
    # Theirs, in lower case
    address: Mapped[str] = mapped_column(Text)
    # When it was sent or received, or when the meeting ended
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    direction: Mapped[str] = mapped_column(Text)
    # By the provider's ids, so it is found again once its account, removed meanwhile, is back
    account_id: Mapped[str] = mapped_column(Text)
    thread_id: Mapped[str | None] = mapped_column(Text)
    email_id: Mapped[str | None] = mapped_column(Text)
    calendar_id: Mapped[str | None] = mapped_column(Text)
    event_id: Mapped[str | None] = mapped_column(Text)
    # The same in every calendar that has it
    meeting: Mapped[str | None] = mapped_column(Text)


class PeopleLookback(Base):
    """How far back you chose is `connections.people_back`."""

    __tablename__ = "people_lookbacks"
    __table_args__ = tuple(CheckConstraint(check, name=name) for name, check in LOOKBACK_CHECKS.items())

    connection_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("connections.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[UUID] = user_id_column()
    # What you send from then on is new mail's to follow
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # All you sent between this and `started_at` was read
    reached_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # There is nothing older
    exhausted: Mapped[bool] = mapped_column(Boolean, server_default=false())
    emails: Mapped[int] = mapped_column(Integer, server_default="0")
    people: Mapped[int] = mapped_column(Integer, server_default="0")
    next_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    failures: Mapped[int] = mapped_column(Integer, server_default="0")
    problem: Mapped[str | None] = mapped_column(Text)
    # Those you sent from, aliases included: none of them is someone else
    own_addresses: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")


class KeepInTouch(Base):
    __tablename__ = "keep_in_touch"
    __table_args__ = (
        CheckConstraint("every_days BETWEEN 1 AND 730", name="every_days"),
        UniqueConstraint("person_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    person_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("people.id"))
    every_days: Mapped[int] = mapped_column(Integer)
    # When you chose it: counted from then for someone you were never in touch with
    since: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # The last follow-up it gave, unless Jess closed it
    item_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("items.id"), index=True)
