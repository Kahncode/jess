"""What you add, typed, spoken or shared, until it is sorted (features §5, tech §1.16)."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    ARRAY,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    Uuid,
    false,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column


class Capture(Base):
    """
    One thing added, under the id its device gave it, which makes sending it again add nothing.

    Its text, or its file until that became text: the file is in the captures' folder, under the capture's id
    (`jess.commands.captures.files`), exactly while `media_type` is set. Its own trigger writes the live events. What
    was said with it is plain ids: something removed since never stops a capture. Undoing the line that made its item
    removes both.
    """

    __tablename__ = "captures"
    __table_args__ = (
        CheckConstraint(
            "source IN ('typed', 'voice', 'pasted', 'picture', 'shared', 'mail', 'file', 'meeting')", name="source"
        ),
        # What isn't your own words is outside material, whatever the device says (tech §1.3)
        CheckConstraint("outside OR source IN ('typed', 'voice')", name="outside"),
        CheckConstraint("state IN ('waiting', 'failed', 'to_read', 'to_sort', 'sorted')", name="state"),
        # An email's text is never kept, what is found in it is (tech §5.1); and a file is a source of its own (§2.9)
        CheckConstraint(
            "text IS NOT NULL OR media_type IS NOT NULL OR source IN ('mail', 'file', 'meeting')", name="content"
        ),
        CheckConstraint("state NOT IN ('waiting', 'failed') OR media_type IS NOT NULL", name="kept"),
        CheckConstraint(
            "(state <> 'failed' OR failure IS NOT NULL) AND (failure IS NULL OR state IN ('failed', 'to_sort'))"
            " AND (failure IS NULL) = (why IS NULL)",
            name="why",
        ),
        CheckConstraint("priority IN ('urgent', 'high', 'medium', 'low')", name="priority"),
        CheckConstraint("tries >= 0", name="tries"),
        Index("ix_captures_user_id_created_at", "user_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    source: Mapped[str] = mapped_column(Text)
    outside: Mapped[bool] = mapped_column(Boolean)
    text: Mapped[str | None] = mapped_column(Text)
    # The type of its file, from its content
    media_type: Mapped[str | None] = mapped_column(Text)
    # Once transcribed, it waits for you to read it
    read_first: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # Said by you with it: Jess never changes these (D109)
    space_id: Mapped[UUID | None] = mapped_column(Uuid)
    project_id: Mapped[UUID | None] = mapped_column(Uuid)
    priority: Mapped[str | None] = mapped_column(Text)
    label_ids: Mapped[list[UUID]] = mapped_column(ARRAY(Uuid), server_default="{}")
    # The candidate a typed line made
    item_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("items.id", ondelete="CASCADE"), index=True)
    # What a file you added became: gone once you delete it
    source_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("sources.id", ondelete="SET NULL"), index=True)
    # `waiting` to be transcribed, `failed` to be for now, `to_read` by you, `to_sort` by Jess, `sorted`
    state: Mapped[str] = mapped_column(Text)
    # Why it couldn't be transcribed, or sorted: a code, and in words
    failure: Mapped[str | None] = mapped_column(Text)
    why: Mapped[str | None] = mapped_column(Text)
    tries: Mapped[int] = mapped_column(Integer, server_default="0")
    # None once failed: trying again by itself would change nothing
    next_try_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The text of each piece so far, so another try pays for the rest only
    heard: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    # A job is on it until then, unless it was cut short
    working_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The last run that sorted it, and what that changed: undone, it isn't sorted any more
    run_id: Mapped[UUID | None] = mapped_column(Uuid)
    change_set_id: Mapped[UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = created_at_column()


class CaptureThing(Base):
    """
    One thing found in a capture: how Jess read it, and what became of it.

    `reading` is validated by its schema whenever it is written or read (`jess.commands.captures.reading`), as a card's
    action is: a yes, or your answer, carries it out. What comes from outside is `proposed`, with no item, until a yes.
    """

    __tablename__ = "capture_things"
    __table_args__ = (
        UniqueConstraint("capture_id", "position"),
        CheckConstraint(
            "outcome IN ('added', 'matched', 'asked', 'proposed', 'skipped', 'nothing', 'unsorted', 'remembered', 'offered')",
            name="outcome",
        ),
        CheckConstraint(
            "(outcome IN ('proposed', 'skipped', 'nothing', 'remembered', 'offered')) = (item_id IS NULL)", name="item"
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    capture_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("captures.id", ondelete="CASCADE"))
    # In the order they were said
    position: Mapped[int] = mapped_column(Integer)
    outcome: Mapped[str] = mapped_column(Text)
    reading: Mapped[dict[str, Any]] = mapped_column(JSONB)
    # Of an email: doing it is answering that email, so your answer finishes it
    answers: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # The task it became, or the one that was there
    item_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("items.id"), index=True)
    created_at: Mapped[datetime] = created_at_column()
