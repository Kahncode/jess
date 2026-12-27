"""
The free times offered for a meeting (features §14): they hold nothing in the calendar.

Written by code as a run is given them, and closed as your calendars and mail are read, so no command writes them.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, Integer, Text, Uuid, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

OFFER_CHECKS = {
    "people": "cardinality(person_ids) BETWEEN 1 AND 20",
    "times": "cardinality(starts_at) BETWEEN 1 AND 3",
    "minutes": "minutes BETWEEN 5 AND 720",
    "outcome": "outcome IN ('answered', 'taken', 'past', 'replaced')",
}


class OfferedTimes(Base):
    __tablename__ = "offered_times"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in OFFER_CHECKS.items()),
        Index("ix_offered_times_open", "user_id", postgresql_where=text("outcome IS NULL")),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # Whom the meeting is with, in order: no key, as someone removed since is nobody to wait for
    person_ids: Mapped[list[UUID]] = mapped_column(ARRAY(Uuid))
    starts_at: Mapped[list[datetime]] = mapped_column(ARRAY(DateTime(timezone=True)))
    minutes: Mapped[int] = mapped_column(Integer)
    offered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # None while an answer is waited for. `taken`: you were told, once
    outcome: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
