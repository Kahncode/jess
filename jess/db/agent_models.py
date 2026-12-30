"""The keys of your other agents (features §18b, tech §1.20), and what one says it is working on."""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import ARRAY, Boolean, CheckConstraint, Date, DateTime, ForeignKey, LargeBinary, Text, Uuid, false
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column


class AgentKeyRow(Base):
    """
    One key: what it may do, and in which spaces. A removed one stays, for its name in Activity.

    `space_ids` is plain ids: a space removed since lets it reach nothing.
    """

    __tablename__ = "agent_keys"
    __table_args__ = (
        CheckConstraint("name = btrim(name) AND length(name) BETWEEN 1 AND 60", name="name"),
        CheckConstraint("(ends_on IS NULL) = (ends_at IS NULL)", name="ends"),
        CheckConstraint("can_read OR NOT can_talk", name="talk"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    name: Mapped[str] = mapped_column(Text)
    can_read: Mapped[bool] = mapped_column(Boolean)
    can_add: Mapped[bool] = mapped_column(Boolean)
    can_update: Mapped[bool] = mapped_column(Boolean)
    # It may write to Jess in chats of its own (D183): it can learn what Jess knows in these spaces
    can_talk: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # What it writes counts as yours: added at once, and no outside words
    trusted: Mapped[bool] = mapped_column(Boolean, server_default=false())
    space_ids: Mapped[list[UUID]] = mapped_column(ARRAY(Uuid))
    # The last day it works, and the moment that day ends where you are
    ends_on: Mapped[date | None] = mapped_column(Date)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    removed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()


class AgentToken(Base):
    """The secret half of a key, as its SHA-256 only. Never recorded, so no undo brings one back."""

    __tablename__ = "agent_tokens"

    key_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("agent_keys.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    token_hash: Mapped[bytes] = mapped_column(LargeBinary, unique=True)
    created_at: Mapped[datetime] = created_at_column()
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AgentNote(Base):
    """An agent at work on an item, until `until`: one per item."""

    __tablename__ = "agent_notes"
    __table_args__ = (CheckConstraint("length(link) BETWEEN 1 AND 2000", name="link"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    item_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("items.id"), unique=True)
    key_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("agent_keys.id"), index=True)
    link: Mapped[str | None] = mapped_column(Text)
    until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()
