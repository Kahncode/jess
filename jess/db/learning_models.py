"""What Jess learns from (features §3, §4): your answers to what it proposed, and the areas your items have in common."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

ANSWER_CHECKS = {
    "source": "source IN ('pasted', 'picture', 'shared', 'mail', 'file', 'meeting')",
    "kind": "kind IN ('task', 'project', 'waiting', 'someday', 'note', 'fact', 'update')",
    "answer": "answer IN ('accepted', 'changed', 'refused')",
}
AREA_CHECKS = {"name": "name = btrim(name) AND length(name) BETWEEN 1 AND 40"}


class ProposalAnswer(Base):
    """What you did with one thing found in outside material, and what it was proposed as."""

    __tablename__ = "proposal_answers"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in ANSWER_CHECKS.items()),
        Index("ix_proposal_answers_space_id_source_kind", "space_id", "source", "kind"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    thing_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("capture_things.id", ondelete="CASCADE"), unique=True)
    # Where it goes: what you allow is for one space
    space_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("spaces.id"))
    source: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()


class ItemArea(Base):
    """The area of life of an item that none of your labels fits, in Jess's words. Never of one from outside."""

    __tablename__ = "item_areas"
    __table_args__ = tuple(CheckConstraint(check, name=name) for name, check in AREA_CHECKS.items())

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    item_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("items.id"), unique=True)
    name: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
