"""The planned times that passed with their task not done (features §12): history, written by `jess.commands.planning`."""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, ForeignKey, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column


class PassedTime(Base):
    """
    A time a task had, once it passed without the task being done. Kept once, whatever came of it.

    So undoing its new time doesn't have it found again, and how often a task was put off can be counted.
    """

    __tablename__ = "passed_times"
    __table_args__ = (UniqueConstraint("block_id", "starts_at"), CheckConstraint("starts_at < ends_at", name="when"))

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    item_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("items.id", ondelete="CASCADE"), index=True)
    # The block that had it, which may have moved or gone since
    block_id: Mapped[UUID] = mapped_column(Uuid)
    # The day it was on, where you were
    day: Mapped[date] = mapped_column(Date, index=True)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Something in your calendar was there, or you were on a trip that it waits out: it wasn't put off (tech §3.13)
    event_there: Mapped[bool] = mapped_column(Boolean)
    # What gave the task its new time; None: nothing did when it was found
    change_set_id: Mapped[UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = created_at_column()
