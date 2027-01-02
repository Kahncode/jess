"""
The time engine (tech §3.1, §2.4): the routines turned on, the wakes the worker claims, and the runs it records.

- `routines`: a routine registered in code exists here only once a test-fire worked. Written by commands.
- `wakes`: the next time something needs attention. The engine's own schedule, rewritten on every claim and run, so
  the command layer doesn't record it: what you change (a routine) is recorded where you change it.
- `runs`: every run, with what started it, its result and its output. History, never deleted.
"""

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Interval,
    Numeric,
    Text,
    UniqueConstraint,
    Uuid,
    false,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

ROUTINE_NAME = r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$"
ROUTINE_NAME_LENGTH = 100
WAKE_KINDS = "('routine', 'occurrence', 'reminder', 'condition', 'together')"
RUN_KINDS = "('script', 'model', 'agent')"
TRIGGERS = "('wake', 'test_fire', 'chat', 'background', 'routine_part', 'part_try', 'run', 'answer')"
STATUSES = "('running', 'finished', 'interrupted', 'skipped', 'blocked', 'missed', 'stopped')"
RESULTS = "('deliver', 'silent', 'progress', 'failed', 'needs_you')"
OUTPUT_LENGTH = 100_000


class Routine(Base):
    """A routine registered in code (`jess.commands.runs.routines`), turned on by a test-fire that worked."""

    __tablename__ = "routines"
    __table_args__ = (
        UniqueConstraint("user_id", "name"),
        CheckConstraint(f"name ~ '{ROUTINE_NAME}' AND length(name) <= {ROUTINE_NAME_LENGTH}", name="name"),
        CheckConstraint("late_limit_set OR late_limit IS NULL", name="late_limit_set"),
        CheckConstraint("late_limit >= interval '0'", name="late_limit"),
        CheckConstraint("paused OR paused_until IS NULL", name="paused"),
        CheckConstraint("(moved_from IS NULL) = (moved_to IS NULL)", name="moved"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    name: Mapped[str] = mapped_column(Text)
    # The test-fire that turned it on; None: a routine Jess ships, which you kept
    tested_run_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("runs.id"))
    # When you last asked it to run now (`routines.run_now`)
    run_now_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Your late limit for it (tech §3.4): not set, the one its code declares; set, still useful this long after its
    # time, or always when `late_limit` is None
    late_limit_set: Mapped[bool] = mapped_column(Boolean, server_default=false())
    late_limit: Mapped[timedelta | None] = mapped_column(Interval)
    # The space it works for; None: every space. A paused space holds it
    space_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("spaces.id", ondelete="SET NULL"))
    # Paused until that moment, or until resumed when `paused_until` is None (`jess.commands.runs.holds`)
    paused: Mapped[bool] = mapped_column(Boolean, server_default=false())
    paused_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The one time skipped, and the one time moved, with where to: its other times stay
    skipped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    moved_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    moved_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()


class Wake(Base):
    """
    The next time something needs attention, its kind and what it is for.

    `run_id` is the run that claimed it: while it is set, the wake isn't due. A routine's wake goes with the routine.
    An open occurrence's wake is written by the database as the occurrence is (`jess.db.series_models`), and goes
    when it is claimed, or when the occurrence is no longer open. A reminder's and a condition's are written by the
    database too (`jess.db.reminder_models`): a reminder's goes when it is claimed, a condition's moves to its next
    check, and goes once it fired. So is that of each timed block of a task you do together with Jess: it is at the block's
    start, moves and goes with it, and goes when it is claimed (`jess.commands.notifications.together`).
    """

    __tablename__ = "wakes"
    __table_args__ = (
        CheckConstraint(f"kind IN {WAKE_KINDS}", name="kind"),
        CheckConstraint("(kind = 'routine') = (routine_id IS NOT NULL)", name="routine"),
        CheckConstraint("(kind = 'occurrence') = (occurrence_id IS NOT NULL)", name="occurrence"),
        CheckConstraint("(kind = 'reminder') = (reminder_id IS NOT NULL)", name="reminder"),
        CheckConstraint("(kind = 'condition') = (condition_id IS NOT NULL)", name="condition"),
        CheckConstraint("(kind = 'together') = (block_id IS NOT NULL)", name="together"),
        # One wake per routine: its next time; one per open occurrence: when it comes; one per reminder, condition and block
        Index("uq_wakes_routine_id", "routine_id", unique=True),
        Index("uq_wakes_occurrence_id", "occurrence_id", unique=True),
        Index("uq_wakes_reminder_id", "reminder_id", unique=True),
        Index("uq_wakes_condition_id", "condition_id", unique=True),
        Index("uq_wakes_block_id", "block_id", unique=True),
        Index("ix_wakes_due_at", "due_at", postgresql_where=text("run_id IS NULL")),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    kind: Mapped[str] = mapped_column(Text)
    routine_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("routines.id", ondelete="CASCADE"))
    occurrence_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("occurrences.id", ondelete="CASCADE"))
    reminder_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("reminders.id", ondelete="CASCADE"))
    condition_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("conditions.id", ondelete="CASCADE"))
    block_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("blocks.id", ondelete="CASCADE"))
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    run_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("runs.id"))
    created_at: Mapped[datetime] = created_at_column()


class Run(Base):
    """
    One run, a script's, a model call or an agent's: what started it, its job, and once it ends, its result and output.

    A run whose job ended without recording a result is `interrupted`, and has none. One `skipped` because nothing its
    routine reads changed, `blocked` because what it needs is missing, or `stopped` by you, has an output and an end but no
    result.

    A run holds a lease (tech §1.5): a script's lasts as long as its job; a model or agent run's until
    `lease_expires_at`, renewed while it works, and None until it starts. Stop, or an expired lease, moves `fence_token`
    on, and every write with an older one is refused (`jess.db.fencing`).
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
            " AND (status IN ('finished', 'skipped', 'blocked', 'missed', 'stopped'))"
            " = (output IS NOT NULL AND finished_at IS NOT NULL)",
            name="finished",
        ),
        CheckConstraint(
            "(kind <> 'script' OR script IS NOT NULL OR (status = 'missed') = (job_id IS NULL))"
            " AND (status = 'missed') = (decision_id IS NOT NULL)"
            " AND (status <> 'missed' OR late_for IS NOT NULL)",
            name="missed",
        ),
        CheckConstraint(
            "(result = 'failed') = (signature IS NOT NULL) AND signature ~ '^[0-9a-f]{16}$'", name="signature"
        ),
        CheckConstraint("sources_digest ~ '^[0-9a-f]{64}$'", name="sources_digest"),
        CheckConstraint("(trigger = 'wake') = (wake_id IS NOT NULL)", name="wake"),
        CheckConstraint(
            "trigger = 'answer' OR (kind = 'script' AND script IS NULL OR trigger IN ('wake', 'test_fire'))"
            " = (routine IS NOT NULL)",
            name="of_routine",
        ),
        CheckConstraint("(trigger = 'answer') = (resumes_run_id IS NOT NULL)", name="answer"),
        CheckConstraint("(trigger = 'run') = (parent_run_id IS NOT NULL)", name="parent"),
        CheckConstraint(
            "kind <> 'script' OR (trigger IN ('wake', 'test_fire') = (script IS NULL)"
            " AND grants = '{}' AND lease_expires_at IS NULL)",
            name="script",
        ),
        CheckConstraint(
            "(script IS NULL) = (script_version IS NULL)"
            " AND (script IS NULL OR (kind = 'script' AND trigger = 'run' AND status IN ('finished', 'stopped')))"
            " AND script_version ~ '^[0-9a-f]{40}$'",
            name="of_library",
        ),
        CheckConstraint("chat_id IS NULL OR works_for_id IS NULL", name="works_for"),
        CheckConstraint("cost >= 0", name="cost"),
        CheckConstraint("fence_token >= 1", name="fence_token"),
        Index("ix_runs_change_set_id", "change_set_id", postgresql_where=text("change_set_id IS NOT NULL")),
        Index("ix_runs_parent_run_id", "parent_run_id", postgresql_where=text("parent_run_id IS NOT NULL")),
        Index("ix_runs_chat_id", "chat_id", postgresql_where=text("chat_id IS NOT NULL")),
        Index("ix_runs_works_for_id", "works_for_id", postgresql_where=text("works_for_id IS NOT NULL")),
        # A run is resumed once
        Index(
            "uq_runs_resumes_run_id",
            "resumes_run_id",
            unique=True,
            postgresql_where=text("resumes_run_id IS NOT NULL"),
        ),
        Index("ix_runs_user_id_routine_started_at", "user_id", "routine", "started_at"),
        Index("ix_runs_status", "status", postgresql_where=text("status = 'running'")),
        Index("ix_runs_script", "user_id", "script", postgresql_where=text("script IS NOT NULL")),
        Index("ix_runs_decision_id", "decision_id", postgresql_where=text("decision_id IS NOT NULL")),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    kind: Mapped[str] = mapped_column(Text)
    trigger: Mapped[str] = mapped_column(Text)
    # None for a run of no routine: a chat's, background work, or a run another started
    routine: Mapped[str | None] = mapped_column(Text)
    # The script of the library it ran, by its name, and the version of it: recorded once it ended (`jess.tools.scripts`)
    script: Mapped[str | None] = mapped_column(Text)
    script_version: Mapped[str | None] = mapped_column(Text)
    # The wake it was claimed from; none for a test-fire. Not a key: the wake moves on, or goes
    wake_id: Mapped[UUID | None] = mapped_column(Uuid)
    # The queue's job that runs it (`procrastinate_jobs`); none for a missed run
    job_id: Mapped[int | None] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(Text)
    result: Mapped[str | None] = mapped_column(Text)
    output: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = created_at_column()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # A failed run's normalised error, hashed: failures with one signature are one problem, and raise one alert
    signature: Mapped[str | None] = mapped_column(Text)
    # The change markers of the routine's sources when it ran, hashed; None when one of them has none
    sources_digest: Mapped[str | None] = mapped_column(Text)
    # The time it was for, when its wake came due while Jess was offline: it ran late, or was missed
    late_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # A missed run's card: "Missed 2 things while I was offline"
    decision_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("decisions.id"))
    # The run that started it
    parent_run_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("runs.id"))
    # The run that asked you something and ended: your answer started this one, from its `state`
    resumes_run_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("runs.id"))
    # The chat it is a turn of, until the chat is deleted
    chat_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("chats.id", ondelete="SET NULL"))
    # The chat that handed it its work, until the chat is deleted: it reports there (`jess.chat.work`)
    works_for_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("chats.id", ondelete="SET NULL"))
    # The agent of yours that asked for it, by its key: nothing in it counts as asked for by you (tech §1.20)
    agent_key_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("agent_keys.id"))
    # Where it was (`jess.commands.runs.parking`): of a run that asked you, or of a chat's turn at work
    # JSON, as it holds what is sent to a model again, byte for byte
    state: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))
    # The item it works on. Not a key: an undo may remove the item
    item_id: Mapped[UUID | None] = mapped_column(Uuid)
    # The one change set of all it writes, its parent's for a sub-run: a turn is undone together. None for a script
    change_set_id: Mapped[UUID | None] = mapped_column(Uuid)
    # The tools it was offered, by name: any other is refused (`jess.tools.executor`)
    grants: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    # It read something someone else may have written
    tainted: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # In US dollars, as providers bill (D95)
    cost: Mapped[Decimal] = mapped_column(Numeric(12, 6), server_default="0")
    lease_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    fence_token: Mapped[int] = mapped_column(BigInteger, server_default="1")

    @property
    def of_routine(self) -> str:
        """The routine of a run that has one, as every script's does."""
        assert self.routine is not None  # noqa: S101 - `ck_runs_of_routine`
        return self.routine
