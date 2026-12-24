"""Going back to a time, and undoing it (tech §2.8): what each one did."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column


class GoBack(Base):
    """
    One going back or its undoing, as the host updater reported it: history, written once and never changed.

    It is in the database Jess runs on after it: undoing goes back to a database that knows nothing of what it undoes,
    so the newest row that went back is the one that can be undone. `id` is the approval's.
    """

    __tablename__ = "go_backs"
    __table_args__ = (
        CheckConstraint("action IN ('go_back', 'undo') AND outcome IN ('done', 'failed')", name="outcome"),
        CheckConstraint("(action = 'go_back') = (at IS NOT NULL)", name="at"),
        CheckConstraint("(undo_until IS NOT NULL) = (action = 'go_back' AND outcome = 'done')", name="undo_until"),
        CheckConstraint("length(reason) <= 2000", name="reason"),
        Index("ix_go_backs_user_id_happened_at", "user_id", "happened_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    action: Mapped[str] = mapped_column(Text)
    outcome: Mapped[str] = mapped_column(Text)
    # The moment Jess went back to
    at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Until when the database left stays on the server
    undo_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str | None] = mapped_column(Text)
    happened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Its line in Activity
    change_set_id: Mapped[UUID] = mapped_column(Uuid)
    created_at: Mapped[datetime] = created_at_column()
