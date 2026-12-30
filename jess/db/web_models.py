"""The search engines Jess leaves alone (tech §5.4). The instance's own, not user data: its runs share the addresses they ask from."""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base


class EngineRest(Base):
    """One that refused, until it is asked again by that route. Its row goes once it answers there."""

    __tablename__ = "engine_rests"
    __table_args__ = (
        CheckConstraint("refusals >= 1", name="refusals"),
        CheckConstraint("route IN ('direct', 'home')", name="route"),
    )

    engine: Mapped[str] = mapped_column(Text, primary_key=True)
    # Where it was asked from (`shared.home_contract.Route`): one that refuses a server may answer a home
    route: Mapped[str] = mapped_column(Text, primary_key=True)
    # In a row
    refusals: Mapped[int] = mapped_column(Integer)
    until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
