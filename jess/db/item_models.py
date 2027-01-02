"""
Items and their side tables (tech §2.2): one table for every preset, with every facet as a typed column.

Rules that span rows are the database's too (`jess/migrations/sql/0004_items.sql`), checked when each command ends:
a parent is never inside its child, nor a `blocks` link ahead of itself; an item has its parent's space (the key
`fk_items_parent_id_items`); and an item has an open wait exactly while its status is waiting.
"""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    Uuid,
    false,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

STATUSES = "('not_started', 'planned', 'in_progress', 'waiting', 'done', 'paused', 'dropped')"


def _item_id() -> Mapped[UUID]:
    return mapped_column(Uuid, ForeignKey("items.id"), index=True)


class Item(Base):
    """
    An item: a task, project, goal or objective is a preset over the same facets (features §3).

    Nothing is deleted: an unwanted item is dropped, with the open items under it, which share its `drop_id` so they
    come back together. Its origin (`origin_kind`, `origin_ref`, `tainted`) never changes: the app account can't
    update those columns.
    """

    __tablename__ = "items"
    __table_args__ = (
        UniqueConstraint("id", "space_id"),
        # An item has its parent's space: checked when the command ends, so a whole tree moves in one statement
        ForeignKeyConstraint(
            ["parent_id", "space_id"], ["items.id", "items.space_id"], deferrable=True, initially="DEFERRED"
        ),
        CheckConstraint("parent_id <> id", name="parent"),
        CheckConstraint("title = btrim(title) AND length(title) BETWEEN 1 AND 500", name="title"),
        CheckConstraint("length(body) <= 100000", name="body"),
        CheckConstraint("preset IN ('task', 'project', 'goal', 'objective', 'follow_up')", name="preset"),
        CheckConstraint("state IN ('candidate', 'active')", name="state"),
        CheckConstraint(f"status IN {STATUSES}", name="status"),
        CheckConstraint("priority IN ('urgent', 'high', 'medium', 'low')", name="priority"),
        CheckConstraint("owner IN ('you', 'jess', 'together')", name="owner"),
        CheckConstraint("done_kind IN ('finite', 'ongoing')", name="done_kind"),
        CheckConstraint("estimate_min BETWEEN 1 AND 100000", name="estimate_min"),
        CheckConstraint("took IN ('quicker', 'about_right', 'longer')", name="took"),
        CheckConstraint("mode IN ('deep', 'quick', 'call', 'email', 'errand', 'admin', 'social')", name="mode"),
        CheckConstraint(
            "(time_box_start IS NULL) = (time_box_end IS NULL) AND time_box_start <= time_box_end", name="time_box"
        ),
        CheckConstraint("review_rhythm IN ('weekly', 'monthly', 'quarterly', 'yearly')", name="review_rhythm"),
        CheckConstraint(
            "origin_kind IN ('you', 'jess_breakdown', 'jess_left', 'extracted', 'import', 'agent')", name="origin_kind"
        ),
        CheckConstraint("origin_kind <> 'extracted' OR tainted", name="extracted_is_tainted"),
        # A candidate has no priority yet (features §3), but the one you typed with it (D109), or your agent gave
        CheckConstraint("state = 'active' OR priority IS NULL OR origin_kind IN ('you', 'agent')", name="candidate"),
        CheckConstraint("status <> 'done' OR done_at IS NOT NULL", name="done_at"),
        CheckConstraint(
            "(status = 'dropped') = (drop_id IS NOT NULL) AND (drop_id IS NULL) = (status_before_drop IS NULL)"
            " AND status_before_drop <> 'dropped'",
            name="dropped",
        ),
        Index("ix_items_user_id_space_id", "user_id", "space_id"),
        Index("ix_items_drop_id", "drop_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    space_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("spaces.id"))
    parent_id: Mapped[UUID | None] = mapped_column(Uuid, index=True)
    title: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text, server_default="")
    body_revision_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("body_revisions.id", deferrable=True, initially="DEFERRED", use_alter=True)
    )
    preset: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text, server_default="active")
    status: Mapped[str] = mapped_column(Text, server_default="not_started")
    priority: Mapped[str | None] = mapped_column(Text)
    owner: Mapped[str] = mapped_column(Text, server_default="you")
    done_kind: Mapped[str] = mapped_column(Text)
    due: Mapped[date | None] = mapped_column(Date)
    estimate_min: Mapped[int | None] = mapped_column(Integer)
    # How long it took beside that, as you said once it was done: what is learned from it is in `jess.commands.pace`
    took: Mapped[str | None] = mapped_column(Text)
    mode: Mapped[str | None] = mapped_column(Text)
    place_id: Mapped[UUID | None] = mapped_column(
        Uuid, ForeignKey("places.id", deferrable=True, initially="DEFERRED"), index=True
    )
    splittable: Mapped[bool] = mapped_column(Boolean, server_default=false())
    fixed: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # With its people, only when all of them can be reached (D140): `item_people` names them
    reach_people: Mapped[bool] = mapped_column(Boolean, server_default=false())
    time_box_start: Mapped[date | None] = mapped_column(Date)
    time_box_end: Mapped[date | None] = mapped_column(Date)
    review_rhythm: Mapped[str | None] = mapped_column(Text)
    jess_paused: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # Not planned before that day: you moved it to a later week
    plan_from: Mapped[date | None] = mapped_column(Date)
    # At the last replan, its due date was beyond the planned weeks and no longer had the time it needs (tech §3.5)
    due_at_risk: Mapped[bool] = mapped_column(Boolean, server_default=false())
    origin_kind: Mapped[str] = mapped_column(Text)
    origin_ref: Mapped[UUID | None] = mapped_column(Uuid)
    tainted: Mapped[bool] = mapped_column(Boolean, server_default=false())
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    drop_id: Mapped[UUID | None] = mapped_column(Uuid)
    status_before_drop: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()


class ItemLink(Base):
    """`from_item` blocks `to_item`, or serves it. Links work across spaces; `blocks` never loops."""

    __tablename__ = "item_links"
    __table_args__ = (
        UniqueConstraint("kind", "from_item_id", "to_item_id"),
        CheckConstraint("kind IN ('blocks', 'serves')", name="kind"),
        CheckConstraint("from_item_id <> to_item_id", name="not_itself"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    kind: Mapped[str] = mapped_column(Text)
    from_item_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("items.id"))
    to_item_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("items.id"), index=True)
    created_at: Mapped[datetime] = created_at_column()


class WaitingOn(Base):
    """Who an item waits on, for what, and when to chase. Open while `closed_at` is null: one per item at most."""

    __tablename__ = "waiting_on"
    __table_args__ = (
        CheckConstraint("who = btrim(who) AND length(who) BETWEEN 1 AND 200", name="who"),
        CheckConstraint("what = btrim(what) AND length(what) BETWEEN 1 AND 500", name="what"),
        Index("uq_waiting_on_open_item_id", "item_id", unique=True, postgresql_where=text("closed_at IS NULL")),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    item_id: Mapped[UUID] = _item_id()
    who: Mapped[str] = mapped_column(Text)
    what: Mapped[str] = mapped_column(Text)
    chase_on: Mapped[date] = mapped_column(Date)
    opened_at: Mapped[datetime] = created_at_column()
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Label(Base):
    """A life area (features §4): in use, or suggested or declined by Jess. Its name is unique ignoring case."""

    __tablename__ = "labels"
    __table_args__ = (
        CheckConstraint("name = btrim(name) AND length(name) BETWEEN 1 AND 40", name="name"),
        CheckConstraint("state IN ('in_use', 'suggested', 'declined')", name="state"),
        Index("uq_labels_user_id_lower_name", "user_id", text("lower(name)"), unique=True),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    name: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(Text, server_default="in_use")
    created_at: Mapped[datetime] = created_at_column()


class ItemLabel(Base):
    __tablename__ = "item_labels"
    __table_args__ = (UniqueConstraint("item_id", "label_id"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    item_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("items.id"))
    label_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("labels.id"), index=True)


class ItemEvent(Base):
    """
    The update log, append-only for the app account: status changes, notes and comments.

    Status changes are written by the database when an item's status changes, undo included. `item_id` and the
    change set are plain references, so the log outlives an item whose creation was undone.
    """

    __tablename__ = "item_events"
    __table_args__ = (
        CheckConstraint("kind IN ('status', 'note', 'comment')", name="kind"),
        CheckConstraint("actor IN ('you', 'jess', 'system', 'agent')", name="actor"),
        CheckConstraint(
            "CASE WHEN kind = 'status' THEN to_status IS NOT NULL AND text IS NULL"
            " ELSE from_status IS NULL AND to_status IS NULL AND length(text) BETWEEN 1 AND 10000 END",
            name="values",
        ),
        Index("ix_item_events_item_id_id", "item_id", "id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, server_default=func.uuidv7())
    user_id: Mapped[UUID] = user_id_column()
    item_id: Mapped[UUID] = mapped_column(Uuid)
    kind: Mapped[str] = mapped_column(Text)
    actor: Mapped[str] = mapped_column(Text)
    change_set_id: Mapped[UUID] = mapped_column(Uuid)
    run_id: Mapped[UUID | None] = mapped_column(Uuid)
    from_status: Mapped[str | None] = mapped_column(Text)
    to_status: Mapped[str | None] = mapped_column(Text)
    text: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()


class BodyRevision(Base):
    """Every saved body of an item; the item names its current one, which a save must start from."""

    __tablename__ = "body_revisions"
    __table_args__ = (CheckConstraint("length(body) <= 100000", name="body"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    item_id: Mapped[UUID] = _item_id()
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
