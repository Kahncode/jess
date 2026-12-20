"""Updates that ask first (tech §1.10): the versions the host updater offered, and what each update did."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

VERSION = r"^\d+\.\d+\.\d+$"
IMAGE = r"^[a-z0-9][a-z0-9._/:-]*@sha256:[0-9a-f]{64}$"
NOTES_LENGTH = 20000
ANSWERS = "('install', 'skip')"
OUTCOMES = "('updated', 'rolled_back', 'rollback_failed', 'stopped', 'failed')"


class UpdateOffer(Base):
    """
    A version the updater offered, verified, by its exact image: a yes is for this row alone.

    `answer` is written by the card's answer (`jess.commands.updates`), so undoing the answer clears it. A new image
    for the same version is a new offer, with no answer.
    """

    __tablename__ = "update_offers"
    __table_args__ = (
        UniqueConstraint("user_id", "version", "image"),
        CheckConstraint(f"version ~ '{VERSION}' AND running_version ~ '^[0-9A-Za-z.+-]{{1,64}}$'", name="versions"),
        CheckConstraint(f"image ~ '{IMAGE}'", name="image"),
        CheckConstraint(f"length(notes) <= {NOTES_LENGTH}", name="notes"),
        CheckConstraint(f"answer IN {ANSWERS}", name="answer"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    version: Mapped[str] = mapped_column(Text)
    image: Mapped[str] = mapped_column(Text)
    # The release that ran when it was offered
    running_version: Mapped[str] = mapped_column(Text)
    # The release notes, as plain text
    notes: Mapped[str] = mapped_column(Text)
    answer: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()


class UpdateResult(Base):
    """
    What one update did, as the updater reported it: history, written once per result and never changed.

    `id` is the updater's own, so a result sent again is recorded once.
    """

    __tablename__ = "update_results"
    __table_args__ = (
        CheckConstraint(f"outcome IN {OUTCOMES}", name="outcome"),
        CheckConstraint(
            f"version ~ '{VERSION}' AND from_version ~ '^[0-9A-Za-z.+-]{{1,64}}$'",
            name="versions",
        ),
        CheckConstraint(f"length(notes) <= {NOTES_LENGTH} AND length(reason) <= 2000", name="text"),
        Index("ix_update_results_user_id_happened_at", "user_id", "happened_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    outcome: Mapped[str] = mapped_column(Text)
    version: Mapped[str] = mapped_column(Text)
    from_version: Mapped[str] = mapped_column(Text)
    notes: Mapped[str] = mapped_column(Text)
    reason: Mapped[str | None] = mapped_column(Text)
    happened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Its line in Activity
    change_set_id: Mapped[UUID] = mapped_column(Uuid)
    created_at: Mapped[datetime] = created_at_column()
