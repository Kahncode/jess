"""A goal's measures and their readings (tech §2.2): tables only, until their milestone."""

from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Numeric, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column


class Measure(Base):
    """A KPI of an item, with its target and how it is measured. Table only, until measures are built."""

    __tablename__ = "measures"
    __table_args__ = (
        CheckConstraint("name = btrim(name) AND length(name) BETWEEN 1 AND 200", name="name"),
        CheckConstraint("method IN ('script', 'derived', 'asked')", name="method"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    item_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("items.id"), index=True)
    name: Mapped[str] = mapped_column(Text)
    unit: Mapped[str | None] = mapped_column(Text)
    target: Mapped[Decimal | None] = mapped_column(Numeric)
    method: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()


class MeasureReading(Base):
    """One value of a measure. Table only."""

    __tablename__ = "measure_readings"

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    measure_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("measures.id"), index=True)
    value: Mapped[Decimal] = mapped_column(Numeric)
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
