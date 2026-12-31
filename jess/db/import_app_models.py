"""An import read from an app you connected (tech §4.8): which one, how far it is, and what came of it."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, Text, Uuid, false
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column


class ImportApp(Base):
    """Beside the import's row, whose dump it fills. None of what was read is here: that is in `imports/`."""

    __tablename__ = "import_apps"
    __table_args__ = (
        CheckConstraint("length(bring) BETWEEN 1 AND 2000", name="bring"),
        CheckConstraint("tries >= 0", name="tries"),
        CheckConstraint("(stuck IS NULL) = (stuck_why IS NULL)", name="stuck"),
    )

    import_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("imports.id"), primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # None: you removed the connection since
    server_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("mcp_servers.id", ondelete="SET NULL"), index=True)
    # The part of it you asked for, in your own words. None: all of it
    bring: Mapped[str | None] = mapped_column(Text)
    # The run that reads it. None: none does now
    run_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("runs.id"))
    paused: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # Of its last try, when it stopped before the end: why, and when it goes on
    stuck: Mapped[str | None] = mapped_column(Text)
    stuck_why: Mapped[str | None] = mapped_column(Text)
    tries: Mapped[int] = mapped_column(Integer, server_default="0")
    next_try_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Once it was read, `[{"kind", "came", "said"}]`: how many came of each kind, and how many the app says there are
    counts: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB(none_as_null=True))
    # What couldn't be read: `[{"kind", "id", "why"}]`
    unread: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB(none_as_null=True))
    created_at: Mapped[datetime] = created_at_column()
