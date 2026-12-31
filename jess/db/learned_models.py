"""
What Jess was asked to do before (D170), and what it looked back on (D164). Bookkeeping, in no change set.

The words you asked with go with their chat.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, Text, UniqueConstraint, Uuid, false
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column


class AskedTask(Base):
    """One request of a chat that took steps."""

    __tablename__ = "asked_tasks"
    __table_args__ = (
        CheckConstraint("length(said) BETWEEN 1 AND 4000", name="said"),
        UniqueConstraint("run_id"),
        Index("ix_asked_tasks_words", "words", postgresql_using="gin"),
        Index("ix_asked_tasks_chat_id", "chat_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # The same for each time the same task was asked for: the id of the first
    task_id: Mapped[UUID] = mapped_column(Uuid)
    # The turn that did it
    run_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("runs.id"))
    chat_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("chats.id", ondelete="CASCADE"))
    said: Mapped[str] = mapped_column(Text)
    # What code compares: the starts of its words, and the tools it took
    words: Mapped[list[str]] = mapped_column(ARRAY(Text))
    steps: Mapped[list[str]] = mapped_column(ARRAY(Text))
    # You were asked about this task, or there is nothing in it to keep: it is never asked again
    settled: Mapped[bool] = mapped_column(Boolean, server_default=false())
    created_at: Mapped[datetime] = created_at_column()


class LookBack(Base):
    """A chat, or a run outside one, that Jess looked back on: once."""

    __tablename__ = "look_backs"
    __table_args__ = (UniqueConstraint("chat_id"), UniqueConstraint("run_id"))

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    chat_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("chats.id", ondelete="CASCADE"))
    # The run it was about, or the chat's last one then
    run_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("runs.id"))
    created_at: Mapped[datetime] = created_at_column()
