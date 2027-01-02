"""The views you keep (features §19b): a name, the kind of view, and the filter it opens with."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, Index, Integer, Text, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

KEPT_VIEW_CHECKS = {
    "name": "name = btrim(name) AND length(name) BETWEEN 1 AND 60",
    "kind": "kind IN ('list', 'week')",
    "owner": "owner IN ('you', 'jess', 'together')",
    "status": "status IN ('not_started', 'planned', 'in_progress', 'waiting', 'done', 'paused', 'dropped')",
    "due": "due = 'this_month'",
    "planned": "planned IN ('today', 'no_time')",
    "asked": "length(asked) BETWEEN 1 AND 200",
}


class KeptView(Base):
    """
    A view you keep, at its place among them.

    What it filters by are plain references, not keys: a label, a project or a goal may go, and the view then says so
    until you change it. Undo of what removed it makes the view whole again.
    """

    __tablename__ = "kept_views"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in KEPT_VIEW_CHECKS.items()),
        Index("uq_kept_views_user_id_lower_name", "user_id", text("lower(name)"), unique=True),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    name: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    position: Mapped[int] = mapped_column(Integer)
    # What you asked Jess for, in your words. None: you kept it by hand
    asked: Mapped[str | None] = mapped_column(Text)
    space_id: Mapped[UUID | None] = mapped_column(Uuid)
    project_id: Mapped[UUID | None] = mapped_column(Uuid)
    label_id: Mapped[UUID | None] = mapped_column(Uuid)
    owner: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str | None] = mapped_column(Text)
    window_id: Mapped[UUID | None] = mapped_column(Uuid)
    goal_id: Mapped[UUID | None] = mapped_column(Uuid)
    due: Mapped[str | None] = mapped_column(Text)
    planned: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
