"""
The parts of an import (tech §4.8): what is gone through together, what each thing would become, and the questions.

Jess moves a part along as it works; what you answer, and all that is proposed, is written by commands, and undone.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, Text, Uuid
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column


class ImportPart(Base):
    __tablename__ = "import_parts"
    __table_args__ = (
        CheckConstraint("kind IN ('tasks', 'rules', 'notes', 'jobs', 'scripts', 'skills')", name="kind"),
        CheckConstraint("length(title) BETWEEN 1 AND 200", name="title"),
        CheckConstraint("state IN ('waiting', 'preparing', 'prepared', 'asked')", name="state"),
        CheckConstraint("answer IS NULL OR (answer IN ('kept', 'skipped') AND state = 'asked')", name="answer"),
        CheckConstraint("(answer IS NULL) = (answered_at IS NULL)", name="answered_at"),
        CheckConstraint("(failure IS NULL) = (why IS NULL) AND tries >= 0", name="failure"),
        CheckConstraint("(state = 'preparing') = (run_id IS NOT NULL)", name="run"),
        Index("ix_import_parts_import_id_position", "import_id", "position"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    import_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("imports.id"))
    # In the order they are gone through: tasks first
    position: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(Text)
    # A model's words for what is in it, so someone else's
    title: Mapped[str] = mapped_column(Text)
    # Of the rows of a table: what each of its columns means (`importing.columns`)
    columns: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # `prepared`: its card waits for one of the others to be answered. `asked`: it has its card
    state: Mapped[str] = mapped_column(Text, server_default="waiting")
    run_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("runs.id"))
    # Of the last try, when it failed: it is tried again at that time
    failure: Mapped[str | None] = mapped_column(Text)
    why: Mapped[str | None] = mapped_column(Text)
    tries: Mapped[int] = mapped_column(Integer, server_default="0")
    next_try_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    answer: Mapped[str | None] = mapped_column(Text)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()


class ImportThing(Base):
    """What some pieces of a part would become, or why they are left out."""

    __tablename__ = "import_things"
    __table_args__ = (
        CheckConstraint("outcome IN ('proposed', 'skipped', 'left_out')", name="outcome"),
        CheckConstraint("becomes IS NOT NULL OR outcome = 'left_out'", name="becomes"),
        CheckConstraint("cardinality(piece_ids) > 0", name="pieces"),
        Index("ix_import_things_part_id_position", "part_id", "position"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    part_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("import_parts.id"))
    position: Mapped[int] = mapped_column(Integer)
    piece_ids: Mapped[list[UUID]] = mapped_column(ARRAY(Uuid))
    # A task, a rule, a page… (`importing.becoming`); None: nothing was made of it
    becomes: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    why: Mapped[str] = mapped_column(Text)
    # `skipped`: by you, or by Jess when you changed in Jess what it became
    outcome: Mapped[str] = mapped_column(Text)
    # Of a note kept, the lines it added to its page with a link to a note of a part that isn't kept yet
    waiting_lines: Mapped[list[str] | None] = mapped_column(ARRAY(Text))


class ImportQuestion(Base):
    """What Jess can't tell of a part. Each option says what it changes in the things."""

    __tablename__ = "import_questions"
    __table_args__ = (
        CheckConstraint("answer >= 0", name="answer"),
        Index("ix_import_questions_part_id_position", "part_id", "position"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    part_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("import_parts.id"))
    position: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(Text)
    options: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    # Of the one question code asks by itself, who wrote these pieces: the first option is you (`importing.authors`)
    written_pieces: Mapped[list[UUID] | None] = mapped_column(ARRAY(Uuid))
    # The number of the option you picked
    answer: Mapped[int | None] = mapped_column(Integer)
