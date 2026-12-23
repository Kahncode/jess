"""
The time engine (tech §3.1, §2.4): the routines turned on, the wakes the worker claims, and the runs it records.

- `routines`: a routine registered in code exists here only once a test-fire worked. Written by commands.
- `wakes`: the next time something needs attention. The engine's own schedule, rewritten on every claim and run, so
  the command layer doesn't record it: what you change (a routine) is recorded where you change it.
- `runs`: every run, with what started it, its result and its output. History, never deleted.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Text, UniqueConstraint, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

ROUTINE_NAME = r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$"
ROUTINE_NAME_LENGTH = 100
WAKE_KINDS = "('routine', 'occurrence', 'reminder', 'condition')"
RUN_KINDS = "('script')"
TRIGGERS = "('wake', 'test_fire')"
STATUSES = "('running', 'finished', 'interrupted', 'skipped', 'blocked')"
RESULTS = "('deliver', 'silent', 'progress', 'failed', 'needs_you')"
OUTPUT_LENGTH = 100_000


class Routine(Base):
    """A routine registered in code (`jess.commands.runs.routines`), turned on by a test-fire that worked."""

    __tablename__ = "routines"
    __table_args__ = (
        UniqueConstraint("user_id", "name"),
        CheckConstraint(f"name ~ '{ROUTINE_NAME}' AND length(name) <= {ROUTINE_NAME_LENGTH}", name="name"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    name: Mapped[str] = mapped_column(Text)
    # The test-fire that turned it on
    tested_run_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("runs.id"))
    # When you last asked it to run now (`routines.run_now`)
    run_now_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()


class Wake(Base):
    """
    The next time something needs attention, its kind and what it is for.

    `run_id` is the run that claimed it: while it is set, the wake isn't due. A routine's wake goes with the routine.
    An open occurrence's wake is written by the database as the occurrence is (`jess.db.series_models`), and goes
    when it is claimed, or when the occurrence is no longer open. A reminder's and a condition's are written by the
    database too (`jess.db.reminder_models`): a reminder's goes when it is claimed, a condition's moves to its next
    check, and goes once it fired.
    """

    __tablename__ = "wakes"
    __table_args__ = (
        CheckConstraint(f"kind IN {WAKE_KINDS}", name="kind"),
        CheckConstraint("(kind = 'routine') = (routine_id IS NOT NULL)", name="routine"),
        CheckConstraint("(kind = 'occurrence') = (occurrence_id IS NOT NULL)", name="occurrence"),
        CheckConstraint("(kind = 'reminder') = (reminder_id IS NOT NULL)", name="reminder"),
        CheckConstraint("(kind = 'condition') = (condition_id IS NOT NULL)", name="condition"),
        # One wake per routine: its next time; one per open occurrence: when it comes; one per reminder and condition
        Index("uq_wakes_routine_id", "routine_id", unique=True),
        Index("uq_wakes_occurrence_id", "occurrence_id", unique=True),
        Index("uq_wakes_reminder_id", "reminder_id", unique=True),
        Index("uq_wakes_condition_id", "condition_id", unique=True),
        Index("ix_wakes_due_at", "due_at", postgresql_where=text("run_id IS NULL")),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    kind: Mapped[str] = mapped_column(Text)
    routine_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("routines.id", ondelete="CASCADE"))
    occurrence_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("occurrences.id", ondelete="CASCADE"))
    reminder_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("reminders.id", ondelete="CASCADE"))
    condition_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("conditions.id", ondelete="CASCADE"))
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    run_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("runs.id"))
    created_at: Mapped[datetime] = created_at_column()


class Run(Base):
    """
    One run: what started it (a wake, or a test-fire), its job, and once it ends, its result and output.

    A run whose job ended without recording a result is `interrupted`, and has none. One `skipped` because nothing its
    routine reads changed, or `blocked` because what it needs is missing, has an output and an end but no result. Model
    and agent runs (M6) add their columns here.
    """

    __tablename__ = "runs"
    __table_args__ = (
        CheckConstraint(f"kind IN {RUN_KINDS}", name="kind"),
        CheckConstraint(f"trigger IN {TRIGGERS}", name="trigger"),
        CheckConstraint(f"status IN {STATUSES}", name="status"),
        CheckConstraint(f"result IN {RESULTS}", name="result"),
        CheckConstraint(f"routine ~ '{ROUTINE_NAME}' AND length(routine) <= {ROUTINE_NAME_LENGTH}", name="routine"),
        CheckConstraint(f"length(output) <= {OUTPUT_LENGTH}", name="output"),
        CheckConstraint(
            "(status = 'finished') = (result IS NOT NULL)"
            " AND (status IN ('finished', 'skipped', 'blocked')) = (output IS NOT NULL AND finished_at IS NOT NULL)",
            name="finished",
        ),
        CheckConstraint(
            "(result = 'failed') = (signature IS NOT NULL) AND signature ~ '^[0-9a-f]{16}$'", name="signature"
        ),
        CheckConstraint("sources_digest ~ '^[0-9a-f]{64}$'", name="sources_digest"),
        CheckConstraint("(trigger = 'wake') = (wake_id IS NOT NULL)", name="wake"),
        Index("ix_runs_user_id_routine_started_at", "user_id", "routine", "started_at"),
        Index("ix_runs_status", "status", postgresql_where=text("status = 'running'")),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    kind: Mapped[str] = mapped_column(Text)
    trigger: Mapped[str] = mapped_column(Text)
    routine: Mapped[str] = mapped_column(Text)
    # The wake it was claimed from; none for a test-fire. Not a key: the wake moves on, or goes
    wake_id: Mapped[UUID | None] = mapped_column(Uuid)
    # The queue's job that runs it (`procrastinate_jobs`)
    job_id: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(Text)
    result: Mapped[str | None] = mapped_column(Text)
    output: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = created_at_column()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # A failed run's normalised error, hashed: failures with one signature are one problem, and raise one alert
    signature: Mapped[str | None] = mapped_column(Text)
    # The change markers of the routine's sources when it ran, hashed; None when one of them has none
    sources_digest: Mapped[str | None] = mapped_column(Text)
