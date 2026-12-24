"""The onboarding's progress (features §4b): when you first finished it, and what you did with each step."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Text, UniqueConstraint, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, user_id_column

# A step's id, or a feature's as `feature:<id>`: the app's lists name them (web/src/routes/setup/steps.ts)
MARK_KEY = r"^(feature:)?[a-z][a-z0-9-]{0,39}$"


class Onboarding(Base):
    """One row, written when you first pass the last step: from then on, a step a release adds comes as a card."""

    __tablename__ = "onboarding"

    user_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("users.id"), primary_key=True)
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class OnboardingMark(Base):
    """
    What you did with a step or a feature: skipped it, confirmed it, or met it.

    Met: it was there when you finished, or you opened it. Confirmed: you passed one whose data was there already. A step with no mark, after you finished, is new: it arrives as one Inbox card.
    """

    __tablename__ = "onboarding_marks"
    __table_args__ = (
        UniqueConstraint("user_id", "key"),
        CheckConstraint(f"key ~ '{MARK_KEY}'", name="key"),
        CheckConstraint("state IN ('met', 'skipped', 'confirmed')", name="state"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    key: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text)
