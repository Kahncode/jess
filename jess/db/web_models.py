"""The search engines Jess leaves alone (tech §5.4). The instance's own, not user data: every run asks from one address."""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base


class EngineRest(Base):
    """One that refused, until it is asked again. Its row goes once it answers."""

    __tablename__ = "engine_rests"
    __table_args__ = (CheckConstraint("refusals >= 1", name="refusals"),)

    engine: Mapped[str] = mapped_column(Text, primary_key=True)
    # In a row
    refusals: Mapped[int] = mapped_column(Integer)
    until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
