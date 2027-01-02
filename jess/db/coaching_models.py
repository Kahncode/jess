"""The question the coaching asks (tech §3.13): one a time at most, whose yes does one thing for one week."""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, Date, ForeignKey, Integer, SmallInteger, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

QUESTION_CHECKS = {
    "mode": "mode IN ('deep', 'quick', 'call', 'email', 'errand', 'admin', 'social')",
    "weekday": "weekday BETWEEN 0 AND 6",
    "about": (
        "CASE about WHEN 'limit' THEN num_nonnulls(minutes, tasks) = 1 AND item_id IS NULL"
        " WHEN 'objective' THEN item_id IS NOT NULL AND num_nonnulls(minutes, tasks, weekday, mode) = 0 ELSE false END"
    ),
    "limit": "minutes BETWEEN 1 AND 1440 AND tasks BETWEEN 1 AND 100",
    "answer": "answer IN ('yes', 'no')",
}


class CoachingQuestion(Base):
    """
    Written by the part's run as it ends. Only your answer is a command's, so undoing it asks again.

    `limit`: a day's limit for the week alone, on a weekday, on a kind of work, or both. `objective`: an item for the week.
    """

    __tablename__ = "coaching_questions"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in QUESTION_CHECKS.items()),
        UniqueConstraint("part_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # What it was asked in (`routine_run_parts`)
    part_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("routine_run_parts.id"))
    # The only week it is about, by its first day
    week: Mapped[date] = mapped_column(Date)
    about: Mapped[str] = mapped_column(Text)
    minutes: Mapped[int | None] = mapped_column(Integer)
    tasks: Mapped[int | None] = mapped_column(Integer)
    weekday: Mapped[int | None] = mapped_column(SmallInteger)
    mode: Mapped[str | None] = mapped_column(Text)
    item_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("items.id"))
    answer: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
