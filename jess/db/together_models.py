"""A task you do together with Jess (features §9a): Jess's part of it, and the chat its time opens."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column


class TogetherTask(Base):
    """
    One for a task, or for each time of a repeating one. Written by the engine beside the task, so no undo touches it.

    Whoever writes in its chat holds its row, then the chat's.
    """

    __tablename__ = "together_tasks"
    __table_args__ = (
        CheckConstraint(
            "(says IS NULL) = (line IS NULL) AND (says IS NULL) = (makes IS NULL) AND (says IS NULL) = (made IS NULL)",
            name="prepared",
        ),
        CheckConstraint("says IS NULL OR failed IS NULL", name="failed"),
        UniqueConstraint("item_id", "occurrence_id", postgresql_nulls_not_distinct=True),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # Gone with the item, as when adding it is undone
    item_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("items.id", ondelete="CASCADE"))
    # Of a repeating task, the time it is for. A plain reference: an occurrence may go
    occurrence_id: Mapped[UUID | None] = mapped_column(Uuid)
    # Of the task's title and notes as they were when Jess last began its part: another, and it prepares again
    digest: Mapped[str | None] = mapped_column(Text)
    # The last run that ended its part, whatever became of it
    run_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("runs.id"))
    # What it prepared: its name ("The exercises") and what there is, as Markdown, beside the chat
    makes: Mapped[str | None] = mapped_column(Text)
    made: Mapped[str | None] = mapped_column(Text)
    # What Jess says first in the chat, and in the notification
    says: Mapped[str | None] = mapped_column(Text)
    line: Mapped[str | None] = mapped_column(Text)
    # Why it couldn't
    failed: Mapped[str | None] = mapped_column(Text)
    # The same each time the task's time comes. None: none came yet, or you deleted it
    chat_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("chats.id", ondelete="SET NULL"), index=True)
    # The run whose end the chat has
    told_run_id: Mapped[UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = created_at_column()
