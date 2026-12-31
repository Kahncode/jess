"""What was looked up before a task's time (features §11, tech §5.4): one row for each time Jess looked at a task for it."""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Text, UniqueConstraint, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column


class TaskResearch(Base):
    """Written by the engine beside the task, so no undo touches it: a task is never looked at twice as it is."""

    __tablename__ = "task_research"
    __table_args__ = (
        CheckConstraint("state IN ('looking', 'nothing', 'done', 'failed', 'limited')", name="state"),
        CheckConstraint("(state = 'looking') = (ended_at IS NULL)", name="ended"),
        CheckConstraint("state <> 'done' OR question IS NOT NULL", name="asked"),
        UniqueConstraint("run_id"),
        Index("ix_task_research_item_id", "item_id"),
        # One run at a time for a task
        Index("uq_task_research_looking", "item_id", unique=True, postgresql_where=text("state = 'looking'")),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # Gone with the item, as when adding it is undone
    item_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("items.id", ondelete="CASCADE"))
    run_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("runs.id"))
    # The day the task was planned for
    for_day: Mapped[date] = mapped_column(Date)
    # `nothing`: it needs nothing found out, or nothing was found. `limited`: a spending limit stopped it
    state: Mapped[str] = mapped_column(Text, server_default="looking")
    # Of the task's title and notes, as they were
    digest: Mapped[str] = mapped_column(Text)
    # What the researcher was asked
    question: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
