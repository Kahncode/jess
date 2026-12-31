"""
The weekly review (features §10, tech §3.13): one row for each week it plans, and what you settled in it.

- `weekly_reviews`: where it stands. The parts it shows are those of its routine's run (`jess.db.routine_models`), which
  also keeps the part you stopped at.
- `review_questions`: the loose ends it asks about, found once as it opens, each with your answer.
- `review_left_out`: what you took out of the objectives. It isn't suggested the week after.
- `review_times`: the 30 minutes kept for it in the Jess calendar, with its event.

All written by `jess.commands.reviews`. What you say of last week's objectives is on their own rows.
"""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, Text, UniqueConstraint, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

# The same week whichever day it starts on, as `week_objectives` has it
SAME_WEEK = "((week - '2001-01-01'::date + 3) / 7)"
REVIEW_CHECKS = {
    "week": "week > '2001-01-01' AND EXTRACT(isodow FROM week) IN (1, 5, 6, 7)",
    # `replaced`: you never got to it, and the next one's time came
    "state": "state IN ('open', 'done', 'skipped', 'replaced')",
    "ended": "(state = 'open') = (ended_at IS NULL)",
}
QUESTION_CHECKS = {
    "answer": "CASE about WHEN 'no_step' THEN answer IN ('wait', 'step', 'done')"
    " WHEN 'never' THEN answer IN ('next_week', 'not_next_week', 'leave_alone')"
    " WHEN 'in_the_way' THEN answer IN ('first_step', 'avoiding', 'something_else', 'leave_alone') ELSE false END",
}
TIME_CHECKS = {
    "times": "starts_at < ends_at",
    "event": "(event_id IS NULL) = (calendar_id IS NULL)",
}


def _checks(checks: dict[str, str]) -> tuple[CheckConstraint, ...]:
    return tuple(CheckConstraint(check, name=name) for name, check in checks.items())


class WeeklyReview(Base):
    __tablename__ = "weekly_reviews"
    __table_args__ = (
        *_checks(REVIEW_CHECKS),
        Index("uq_weekly_reviews_user_id_week", "user_id", text(SAME_WEEK), unique=True),
        # One is open at a time
        Index("uq_weekly_reviews_open", "user_id", unique=True, postgresql_where=text("state = 'open'")),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # The week it plans, by its first day
    week: Mapped[date] = mapped_column(Date)
    state: Mapped[str] = mapped_column(Text)
    # The run its parts are of (`routine_runs`): the routine's own, or the chat's that opened it early
    run_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("runs.id"))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()


class ReviewQuestion(Base):
    __tablename__ = "review_questions"
    __table_args__ = (*_checks(QUESTION_CHECKS), UniqueConstraint("review_id", "item_id"))

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    review_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("weekly_reviews.id"))
    position: Mapped[int] = mapped_column(Integer)
    # `no_step`: a project without a next step. `never`: what you never get to. `in_the_way`: that, at the third time
    about: Mapped[str] = mapped_column(Text)
    item_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("items.id"))
    # What to do of it: a project's next step when it was asked, or the one you added. Not a key: an undo may remove it
    step_id: Mapped[UUID | None] = mapped_column(Uuid)
    answer: Mapped[str | None] = mapped_column(Text)


class ReviewLeftOut(Base):
    __tablename__ = "review_left_out"
    __table_args__ = (UniqueConstraint("review_id", "item_id"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    review_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("weekly_reviews.id"))
    item_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("items.id"))


class ReviewTime(Base):
    __tablename__ = "review_times"
    __table_args__ = (*_checks(TIME_CHECKS), UniqueConstraint("user_id", "for_at"))

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # The time the routine gives by itself: the row is that review's, wherever you move it
    for_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # The provider's ids. None: you deleted the event, and it isn't written again for that review
    calendar_id: Mapped[str | None] = mapped_column(Text)
    event_id: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
