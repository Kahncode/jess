"""
How you write (D145): the version of its page, and what the interview and your corrections of drafts leave.

- `writing_pages`: one row, written with the page's file (`jess.commands.writing.kept`). It holds no text: its version is
  the id git gives the file's content, which the data repository keeps.
- `writing_interviews`: each interview, with its chat, and what Jess saw in the emails you sent.
- `writing_questions`: what each interview asked, once each.
- `writing_corrections`, `writing_corrected_drafts`: what you changed in drafts, and in which.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, Text, UniqueConstraint, Uuid
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

LINE_LENGTH = 200


class WritingPageRow(Base):
    __tablename__ = "writing_pages"
    __table_args__ = (
        UniqueConstraint("user_id"),
        CheckConstraint("version ~ '^[0-9a-f]{40}$'", name="version"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    version: Mapped[str] = mapped_column(Text)


class WritingInterview(Base):
    __tablename__ = "writing_interviews"
    __table_args__ = (
        CheckConstraint("emails >= 0", name="emails"),
        UniqueConstraint("chat_id"),
        Index("ix_writing_interviews_reading_run_id", "reading_run_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # None until its first question: Jess reads your emails first. It goes with its chat
    chat_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("chats.id", ondelete="CASCADE"))
    # The run that reads emails you sent. None: no account has its mail on
    reading_run_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("runs.id"))
    # How many it read, and what it saw in them, by part: how you write, never a word of theirs
    emails: Mapped[int] = mapped_column(Integer, server_default="0")
    seen: Mapped[list[Any]] = mapped_column(JSONB, server_default="[]")
    created_at: Mapped[datetime] = created_at_column()


class WritingQuestion(Base):
    __tablename__ = "writing_questions"
    __table_args__ = (UniqueConstraint("interview_id", "topic", "part"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    interview_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("writing_interviews.id", ondelete="CASCADE"))
    topic: Mapped[str] = mapped_column(Text)
    # The part it is about, by its name whatever the case
    part: Mapped[str] = mapped_column(Text)
    # Its card, which has the answer. Not a key: undoing the question takes the card away, and it stays asked
    decision_id: Mapped[UUID] = mapped_column(Uuid)


class WritingCorrection(Base):
    __tablename__ = "writing_corrections"
    __table_args__ = (
        CheckConstraint(f"length(line) BETWEEN 1 AND {LINE_LENGTH}", name="line"),
        UniqueConstraint("user_id", "part_id", "line"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    part_id: Mapped[UUID] = mapped_column(Uuid)
    # What the page would say, so that a draft needs it no more
    line: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()


class WritingCorrectedDraft(Base):
    __tablename__ = "writing_corrected_drafts"
    __table_args__ = (UniqueConstraint("correction_id", "draft"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    correction_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("writing_corrections.id", ondelete="CASCADE"))
    # Which draft: its id, whatever wrote it
    draft: Mapped[str] = mapped_column(Text)
