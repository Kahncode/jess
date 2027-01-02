"""
The weekly review and the goals review (features §10, tech §3.13): one row for each, and what you settled in it.

- `reviews`: where it stands. The parts it shows are those of its routine's run (`jess.db.routine_models`), which
  also keeps the part you stopped at.
- `review_questions`: the loose ends it asks about, found once as it opens, each with your answer.
- `review_left_out`: what you took out of the objectives. In a weekly one, it isn't suggested the week after.
- `review_goals`: the goals it went through, and your word on how one went.
- `review_times`: the time kept for it in the Jess calendar, with its event.

All written by `jess.commands.reviews`. What you say of last week's objectives is on their own rows.
"""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Integer, Text, UniqueConstraint, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

# The same week whichever day it starts on, as `week_objectives` has it
SAME_WEEK = "((for_day - '2001-01-01'::date + 3) / 7)"
REVIEW_CHECKS = {
    "kind": "kind IN ('weekly', 'goals')",
    "for_day": "for_day > '2001-01-01' AND (kind <> 'weekly' OR EXTRACT(isodow FROM for_day) IN (1, 5, 6, 7))",
    # `replaced`: you never got to it, and the next one's time came
    "state": "state IN ('open', 'done', 'skipped', 'replaced')",
    "ended": "(state = 'open') = (ended_at IS NULL)",
}
QUESTION_CHECKS = {
    "answer": "CASE about WHEN 'no_step' THEN answer IN ('wait', 'step', 'done')"
    " WHEN 'never' THEN answer IN ('next_week', 'not_next_week', 'leave_alone')"
    " WHEN 'in_the_way' THEN answer IN ('first_step', 'avoiding', 'something_else', 'leave_alone')"
    " WHEN 'number' THEN answer IN ('said', 'wait')"
    " WHEN 'nothing_serves' THEN answer IN ('step', 'wait', 'give_up')"
    " WHEN 'behind' THEN answer IN ('step', 'wait', 'give_up')"
    " WHEN 'not_moved' THEN answer IN ('step', 'wait', 'give_up') ELSE false END",
}
GOAL_CHECKS = {"said": "said IN ('reached', 'partly_reached', 'not_reached')"}
TIME_CHECKS = {
    "kind": "kind IN ('weekly', 'goals')",
    "length": "length_min > 0",
    "times": "starts_at < ends_at",
    "event": "(event_id IS NULL) = (calendar_id IS NULL)",
}


def _checks(checks: dict[str, str]) -> tuple[CheckConstraint, ...]:
    return tuple(CheckConstraint(check, name=name) for name, check in checks.items())


class Review(Base):
    __tablename__ = "reviews"
    __table_args__ = (
        *_checks(REVIEW_CHECKS),
        Index(
            "uq_reviews_user_id_week", "user_id", text(SAME_WEEK), unique=True, postgresql_where=text("kind = 'weekly'")
        ),
        Index("uq_reviews_user_id_for_day", "user_id", "for_day", unique=True, postgresql_where=text("kind = 'goals'")),
        # One of each is open at a time
        Index("uq_reviews_open", "user_id", "kind", unique=True, postgresql_where=text("state = 'open'")),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    kind: Mapped[str] = mapped_column(Text)
    # Which one it is: of a weekly one the first day of the week it plans, of a goals review the day it is for
    for_day: Mapped[date] = mapped_column(Date)
    state: Mapped[str] = mapped_column(Text)
    # The run its parts are of (`routine_runs`): the routine's own, or the chat's that opened it early
    run_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("runs.id"))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()

    @property
    def week(self) -> date:
        """Of a weekly one: the week it plans, by its first day."""
        return self.for_day


class ReviewQuestion(Base):
    __tablename__ = "review_questions"
    __table_args__ = (*_checks(QUESTION_CHECKS), UniqueConstraint("review_id", "item_id", "about"))

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    review_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("reviews.id"))
    position: Mapped[int] = mapped_column(Integer)
    # `no_step`: a project without a next step. `never`: what you never get to. `in_the_way`: that, at the third time.
    # `number`: of a goal, which only you know. In a goals review, what stalled: `nothing_serves`, `behind`, `not_moved`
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
    review_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("reviews.id"))
    item_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("items.id"))


class ReviewGoal(Base):
    """A goal it went through, and how you say it went: your word in the place of what was found."""

    __tablename__ = "review_goals"
    __table_args__ = (*_checks(GOAL_CHECKS), UniqueConstraint("review_id", "item_id"))

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    review_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("reviews.id"))
    item_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("items.id"))
    said: Mapped[str | None] = mapped_column(Text)


class ReviewTime(Base):
    __tablename__ = "review_times"
    __table_args__ = (*_checks(TIME_CHECKS), UniqueConstraint("user_id", "kind", "for_at"))

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    kind: Mapped[str] = mapped_column(Text)
    # How long its routine says, when it was kept: you may have made the event longer since
    length_min: Mapped[int] = mapped_column(Integer)
    # The time the routine gives by itself: the row is that review's, wherever you move it
    for_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # The provider's ids. None: you deleted the event, and it isn't written again for that review
    calendar_id: Mapped[str | None] = mapped_column(Text)
    event_id: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
