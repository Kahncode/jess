"""The texts from outside a classifier read, once each (tech §4.4): by their hash, never the text itself."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column


class CheckedText(Base):
    """
    A text that was checked. One with no row waits to be, and no model reads it.

    With a card, it seemed to give Jess orders: what you answered, kept with it (`about`), says whether models may read it, so undoing your
    answer holds it back again.
    """

    __tablename__ = "checked_texts"
    __table_args__ = (
        UniqueConstraint("user_id", "digest"),
        CheckConstraint("digest ~ '^[0-9a-f]{64}$'", name="digest"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    digest: Mapped[str] = mapped_column(Text)
    decision_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("decisions.id"), index=True)
    created_at: Mapped[datetime] = created_at_column()
