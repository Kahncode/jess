"""
Work Jess offers (features §9, tech §2.6): the kinds it learned, each offer with your answer, and what it looked at.

Whether it may take a kind without asking is a trust rule, `work.<id>`, and never here.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

KIND_CHECKS = {
    "name": "name = btrim(name) AND length(name) BETWEEN 1 AND 60",
    "belongs": "length(belongs) BETWEEN 1 AND 200",
}
OFFER_CHECKS = {
    "about": "item_id IS NOT NULL OR thing_id IS NOT NULL",
    "words": "length(does) BETWEEN 1 AND 100 AND length(asks_before) BETWEEN 1 AND 150",
    "state": "state IN ('waiting', 'open', 'accepted', 'refused', 'began', 'withdrawn')",
    "answered": "(state IN ('accepted', 'refused')) = (answered_at IS NOT NULL)",
    "corrected": "corrected_at IS NULL OR state IN ('accepted', 'began')",
}
# Those Jess works on, or worked on
TAKEN = ("accepted", "began")
LOOK_CHECKS = {"about": "(item_id IS NULL) <> (thing_id IS NULL)", "tries": "tries >= 0"}


class WorkKind(Base):
    """A kind of work, in one space, as Jess named it: "compare offers"."""

    __tablename__ = "work_kinds"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in KIND_CHECKS.items()),
        Index("uq_work_kinds_space_id_lower_name", "space_id", text("lower(name)"), unique=True),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    space_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("spaces.id"))
    # After "Don't ask again to"
    name: Mapped[str] = mapped_column(Text)
    # What belongs to it, for the model that tells the next one. None: it was named beside someone else's words
    belongs: Mapped[str | None] = mapped_column(Text)
    # Named beside someone else's words, and you haven't said yes to it yet: no model is told of it
    outside: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = created_at_column()


class WorkOffer(Base):
    """
    What Jess would do for a task of yours, or about something found in a source, and what became of it.

    `waiting`: for room among the open cards. `open`: its card is. `began`: you allow that kind, so it wasn't asked.
    """

    __tablename__ = "work_offers"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in OFFER_CHECKS.items()),
        Index("ix_work_offers_item_id", "item_id"),
        Index("ix_work_offers_thing_id", "thing_id"),
        Index("ix_work_offers_kind_id", "kind_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # Gone with it, as when adding it is undone. Of something found in a source, once it is a task
    item_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("items.id", ondelete="CASCADE"))
    thing_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("capture_things.id", ondelete="CASCADE"))
    # None: its space was removed, and the kind with it
    kind_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("work_kinds.id"))
    # The run that thought of it, whose sources the work has
    run_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("runs.id"))
    # After "Should I", and what still needs your yes, after "I'd still ask before I"
    does: Mapped[str] = mapped_column(Text)
    asks_before: Mapped[str | None] = mapped_column(Text)
    # The hash of the task's words and space it was thought of for. Empty: of something found in a source
    words: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # When you said that what came of it wasn't right
    corrected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()


class WorkLook(Base):
    """
    The state in which Jess looked at a task, or at an offer of a source, for work to offer: once for each.

    Written by the engine, so no undo touches it.
    """

    __tablename__ = "work_looks"
    __table_args__ = tuple(CheckConstraint(check, name=name) for name, check in LOOK_CHECKS.items())

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    item_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("items.id", ondelete="CASCADE"), unique=True)
    thing_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("capture_things.id", ondelete="CASCADE"), unique=True
    )
    # The hash of its words and space
    words: Mapped[str] = mapped_column(Text)
    # Since when they are so: a task you are still writing isn't looked at
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # The last look at this state. None: none yet
    run_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("runs.id"))
    # The looks at it that failed, and when it is looked at again. None: it isn't
    tries: Mapped[int] = mapped_column(Integer, server_default="0")
    again_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # When it was last looked at again as something you never get to (`jess.commands.slow_burn.preparing`)
    never_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
