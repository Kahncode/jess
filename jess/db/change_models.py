"""The change sets of the command layer and what each changed (tech §2.1, §2.7): undo and Activity read them."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, Text, UniqueConstraint, Uuid, false, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column


class ChangeSet(Base):
    """
    One command's changes, or one failure, as Activity shows it (tech §2.1, §2.7).

    `space_id` is a plain tag: a removed space keeps its history. An undo names the change set it undid in `undoes`,
    unique, so a change set is undone at most once.

    The turn of a run is one change set, written over several transactions: its summary says more as the turn goes on.
    """

    __tablename__ = "change_sets"
    __table_args__ = (
        CheckConstraint("actor IN ('you', 'jess', 'system', 'agent')", name="actor"),
        CheckConstraint(
            "(actor = 'agent') = (agent_key_id IS NOT NULL) AND (NOT outside OR actor = 'agent')", name="agent"
        ),
        CheckConstraint("length(summary) BETWEEN 1 AND 500", name="summary"),
        Index("ix_change_sets_user_id_id", "user_id", "id"),
        Index("ix_change_sets_agent_key_id", "agent_key_id", postgresql_where=text("agent_key_id IS NOT NULL")),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    created_at: Mapped[datetime] = created_at_column()
    actor: Mapped[str] = mapped_column(Text)
    command: Mapped[str | None] = mapped_column(Text)
    summary: Mapped[str] = mapped_column(Text)
    space_id: Mapped[UUID | None] = mapped_column(Uuid)
    undoes: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("change_sets.id"), unique=True)
    failure: Mapped[str | None] = mapped_column(Text)
    # The key of the agent that did it (`jess.db.agent_models`): a plain tag, as the space
    agent_key_id: Mapped[UUID | None] = mapped_column(Uuid)
    # The words it wrote are someone else's (tech §1.3): the key wasn't trusted then
    outside: Mapped[bool] = mapped_column(Boolean, server_default=false())


class Change(Base):
    """
    One row's values before and after a change set, written by the command layer's trigger.

    `before` is null for a row the change set added, `after` for one it removed; for a changed row, both hold only the
    columns that changed. The change set row is written after its changes, so the key is checked at commit.
    """

    __tablename__ = "changes"
    __table_args__ = (
        UniqueConstraint("change_set_id", "table_name", "row_id"),
        CheckConstraint("before IS NOT NULL OR after IS NOT NULL", name="values"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, server_default=func.uuidv7())
    change_set_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("change_sets.id", deferrable=True, initially="DEFERRED")
    )
    user_id: Mapped[UUID] = user_id_column()
    table_name: Mapped[str] = mapped_column(Text)
    row_id: Mapped[UUID] = mapped_column(Uuid)
    before: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    after: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
