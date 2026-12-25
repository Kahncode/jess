"""Decision cards (tech §2.4 `decisions`, features §9b): typed questions anything in Jess can ask, answered once."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, Text, Uuid, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

TEMPLATES = "('choose', 'approve', 'confirm', 'fill_in')"
STATES = "('open', 'answered', 'dismissed', 'expired')"


class Decision(Base):
    """
    A decision card: its kind (registered in code), template and payload, the matter it is about, and its answer.

    `payload` and `answer` are validated by the template's schema whenever they are written or read
    (`jess.commands.decisions.templates`). An approval stores the exact command its yes runs in `action`. A matter has
    at most one open card: `matter_key` names it, and `material` is the state it was raised with, so a card dismissed
    or answered isn't raised again until something material changed. `version` grows each time the card changes: an
    answer names the version it answers.
    """

    __tablename__ = "decisions"
    __table_args__ = (
        CheckConstraint(f"template IN {TEMPLATES}", name="template"),
        CheckConstraint(f"state IN {STATES}", name="state"),
        CheckConstraint("kind ~ '^[a-z][a-z0-9_.]{0,79}$'", name="kind"),
        CheckConstraint("length(matter_key) BETWEEN 1 AND 200 AND length(material) <= 200", name="matter"),
        CheckConstraint("(template = 'approve') = (action IS NOT NULL)", name="action"),
        CheckConstraint("template <> 'approve' OR expires_at IS NOT NULL", name="approval_expires"),
        CheckConstraint("(state = 'answered') <= (answer IS NOT NULL AND answered_at IS NOT NULL)", name="answered"),
        CheckConstraint("state <> 'open' OR (answer IS NULL AND answered_at IS NULL)", name="open"),
        CheckConstraint("version >= 1", name="version"),
        # One open card per matter
        Index(
            "uq_decisions_open_matter", "user_id", "matter_key", unique=True, postgresql_where=text("state = 'open'")
        ),
        Index("ix_decisions_user_id_matter_key_created_at", "user_id", "matter_key", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    kind: Mapped[str] = mapped_column(Text)
    template: Mapped[str] = mapped_column(Text)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    action: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # What its kind keeps with it, by a schema of its own: the times a plan's card offers
    about: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    matter_key: Mapped[str] = mapped_column(Text)
    material: Mapped[str] = mapped_column(Text)
    item_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("items.id"), index=True)
    decide_by: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    state: Mapped[str] = mapped_column(Text)
    answer: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = created_at_column()
