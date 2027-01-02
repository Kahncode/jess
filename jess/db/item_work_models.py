"""Jess's work on tasks (features §9, tech §1.8): one row for each piece of work, one going on per task at most."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    Uuid,
    false,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column


class ItemWork(Base):
    """
    Work on a task of Jess's, or that prepares one of the user's, from its start to its end, over as many runs as it takes.

    Written by the engine beside the task's own rows, so no undo touches it. Whoever changes its state holds its row.
    """

    __tablename__ = "item_work"
    __table_args__ = (
        CheckConstraint("state IN ('held', 'working', 'waiting', 'ended')", name="state"),
        CheckConstraint("(state = 'ended') = (ended_at IS NOT NULL)", name="ended"),
        CheckConstraint("state IN ('held', 'ended') OR run_id IS NOT NULL", name="at_work"),
        CheckConstraint("NOT let_go OR state = 'ended'", name="let_go"),
        CheckConstraint("(limited_at IS NULL) = (limit_room IS NULL)", name="limited"),
        CheckConstraint("in_a_row >= 0", name="in_a_row"),
        UniqueConstraint("run_id"),
        Index("ix_item_work_item_id", "item_id"),
        # One piece of work at a time for a task
        Index("uq_item_work_going_on", "item_id", unique=True, postgresql_where=text("state <> 'ended'")),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # Gone with the item, as when adding it is undone
    item_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("items.id", ondelete="CASCADE"))
    # The time of a repeating task it is for. A plain reference: an occurrence may go
    occurrence_id: Mapped[UUID | None] = mapped_column(Uuid)
    # Of a repeating task, asked for beside its times: what was made for one is made again, or none has come. It ends none
    off_schedule: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # The task is the user's: Jess prepares what was asked, and never closes it
    prepares: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # It is Jess's part of a task you do together, prepared before its time (`jess.db.together_models`)
    together: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # `held`: it starts, or goes on, once nothing holds it. `waiting`: for an answer or a yes of the user's
    state: Mapped[str] = mapped_column(Text, server_default="held")
    # The last run at it
    run_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("runs.id"))
    # The run that asked for it, whose sources it has: a chat's turn. None: the task itself says all
    asked_by_run_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("runs.id"))
    # The offer of Jess's it came from (`jess.db.work_offer_models`). A plain reference: undone, the offer is gone
    offer_id: Mapped[UUID | None] = mapped_column(Uuid)
    # What to do beyond what the task says, as that run wrote it, and the user's own words, found in their message
    asked: Mapped[str | None] = mapped_column(Text)
    said: Mapped[str | None] = mapped_column(Text)
    # What it is at, in a line
    doing: Mapped[str | None] = mapped_column(Text)
    # Its runs in a row that got further without ending it, or were cut
    in_a_row: Mapped[int] = mapped_column(Integer, server_default="0")
    # It waits on someone, as it said: until then
    looks_on: Mapped[date | None] = mapped_column(Date)
    # When a spending limit stopped it, and the room that was left: it goes on once there is more
    limited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    limit_room: Mapped[Decimal | None] = mapped_column(Numeric(16, 8))
    # The change set that finished the task, which Undo in the wrap takes back
    finished_by: Mapped[UUID | None] = mapped_column(Uuid)
    # What the user said is wrong with what it made, in their own words
    corrected: Mapped[str | None] = mapped_column(Text)
    # It counts no more: the task was taken from Jess, closed by the user or left for later. Jess's again, it starts anew
    let_go: Mapped[bool] = mapped_column(Boolean, server_default=false())
    created_at: Mapped[datetime] = created_at_column()
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
