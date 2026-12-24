"""The backups in your bucket (tech §2.8): the cleanups you said yes to, and the monthly restore tests."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, Integer, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

STATES = "('waiting', 'running', 'done', 'failed')"


class BackupCleanup(Base):
    """
    One yes to deleting old backups. Its answer's change set writes it, so undoing the answer takes it away.

    It starts at `not_before`, once Undo is no longer offered: `running` then makes the answer one that can't be undone.
    """

    __tablename__ = "backup_cleanups"
    __table_args__ = (
        CheckConstraint(f"state IN {STATES}", name="state"),
        CheckConstraint("count > 0", name="count"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # The bucket it is for, by its key's id in the vault: a plain id, as a bucket replaced keeps its history
    secret_id: Mapped[UUID] = mapped_column(Uuid)
    # The backups from before it go
    before: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # How many, as the card said
    count: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(Text)
    not_before: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()


class RestoreTest(Base):
    """One monthly restore test, as the host tools reported it: history, written once and never changed."""

    __tablename__ = "restore_tests"
    __table_args__ = (
        CheckConstraint("outcome IN ('passed', 'failed')", name="outcome"),
        CheckConstraint("(outcome = 'failed') = (reason IS NOT NULL)", name="reason"),
        CheckConstraint("length(reason) <= 2000", name="reason_length"),
        Index("ix_restore_tests_user_id_happened_at", "user_id", "happened_at"),
    )

    # The host tools' own
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    outcome: Mapped[str] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    happened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Its line in Activity
    change_set_id: Mapped[UUID] = mapped_column(Uuid)
    created_at: Mapped[datetime] = created_at_column()
