"""The tables, as SQLAlchemy models. The migrations create them; a test checks the two agree."""

from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, MetaData, Text, true
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Constraint names are fixed, so migrations can refer to them
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class WorkerTick(Base):
    """
    The last time each worker showed it was alive, written at a regular interval.

    A system table: it belongs to the instance, not to a user, so it has no `user_id`.
    """

    __tablename__ = "worker_ticks"

    worker: Mapped[str] = mapped_column(Text, primary_key=True)
    ticked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class UpdatePause(Base):
    """
    The update pause, one row: `none`, `draining` or `read_only` (`jess.db.pause`). Only the admin API changes it.

    A system table, without `user_id`.
    """

    __tablename__ = "update_pause"
    __table_args__ = (
        CheckConstraint("id", name="single_row"),
        CheckConstraint("state IN ('none', 'draining', 'read_only')", name="state"),
    )

    id: Mapped[bool] = mapped_column(Boolean, primary_key=True, server_default=true())
    state: Mapped[str] = mapped_column(Text)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
