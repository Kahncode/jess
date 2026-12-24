"""The cleanups of the backups in your bucket that you said yes to (tech §2.8)."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Integer, Text, Uuid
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
