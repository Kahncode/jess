"""
The notes Jess makes before a meeting with other people (features §14). They stay in Jess: nothing sends them.

`meeting_notes`: one row for each event of the calendars' copy that a run was started for, and gone with it. It follows
your calendars, so no command writes it.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, Text, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, user_id_column

NOTE_CHECKS = {
    "digest": "digest ~ '^[0-9a-f]{64}$'",
    "tries": "tries >= 0",
    "made": "(notes IS NULL) = (made_at IS NULL)",
}


class MeetingNotesRow(Base):
    __tablename__ = "meeting_notes"
    __table_args__ = tuple(CheckConstraint(check, name=name) for name, check in NOTE_CHECKS.items())

    event_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("calendar_events.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # Of what they are made from in the event: with another one, they are made again
    digest: Mapped[str] = mapped_column(Text)
    # The last run that was to make them
    run_id: Mapped[UUID] = mapped_column(Uuid)
    # For this digest, the one under way included
    tries: Mapped[int] = mapped_column(Integer)
    # For the screen alone, as `jess.commands.meeting_notes.views` has them. None: not made yet
    notes: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    made_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
