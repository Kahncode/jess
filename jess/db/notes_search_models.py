"""
Looking for the notes of a meeting after it (features §5b, tech §2.9): one search for each meeting, and what each place gave.

- `notes_searches`: a meeting whose notes a routine of yours asked for, whichever calendars it is in, until they are
  gone through or a day is over.
- `found_notes`: the notes a connection gave for it. The fullest are gone through.
- `notes_waits`: a service that asked to wait, until when. Both go when the search ends.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, Text, UniqueConstraint, Uuid
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

SEARCH_CHECKS = {
    "state": "state IN ('looking', 'found', 'none')",
    "next": "(state = 'looking') = (next_look_at IS NOT NULL)",
    "times": "starts_at <= ends_at",
}
FOUND_CHECKS = {"characters": "characters > 0"}


class NotesSearch(Base):
    __tablename__ = "notes_searches"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in SEARCH_CHECKS.items()),
        UniqueConstraint("user_id", "key"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # What a routine calls the meeting (`jess.commands.routines.events`): the same in each of your calendars
    key: Mapped[str] = mapped_column(Text)
    # Its title may be someone else's words
    title: Mapped[str] = mapped_column(Text)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # The connected services that may have them (`mcp_servers`). A file attached to the event is always looked for
    servers: Mapped[list[UUID]] = mapped_column(ARRAY(Uuid))
    # `looking`; `found`, so they are gone through; `none`: they never came
    state: Mapped[str] = mapped_column(Text)
    next_look_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # When a place first gave some, while another had none yet
    first_found_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    run_id: Mapped[UUID | None] = mapped_column(Uuid)
    source_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("sources.id", ondelete="SET NULL"), index=True)
    # When an evening wrap said that they never came, or there was no use in saying it
    told_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()


class FoundNotesRow(Base):
    __tablename__ = "found_notes"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in FOUND_CHECKS.items()),
        UniqueConstraint("search_id", "connection_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    search_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("notes_searches.id", ondelete="CASCADE"))
    # The account whose Drive has them, or the connected service. A plain id, as a source's
    connection_id: Mapped[UUID] = mapped_column(Uuid)
    # How to read them there again (`jess.commands.going_through.meeting_text`)
    external_id: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(Text)
    space_id: Mapped[UUID] = mapped_column(Uuid)
    # How much they say
    characters: Mapped[int] = mapped_column(Integer)
    # Of those to copy, until the search ends: some services let notes expire. None: they are only linked
    text: Mapped[str | None] = mapped_column(Text)


class NotesWait(Base):
    __tablename__ = "notes_waits"
    __table_args__ = (UniqueConstraint("search_id", "server_id"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    search_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("notes_searches.id", ondelete="CASCADE"))
    # A plain id, as in `servers`
    server_id: Mapped[UUID] = mapped_column(Uuid)
    # It isn't asked before
    until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
