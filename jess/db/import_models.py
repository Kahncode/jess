"""
Imports (tech §4.8): what you brought from elsewhere, each thing in it, and what became of it.

None holds any content: that is in `imports/`, for a time (`jess.commands.imports`). Commands write only what was decided
of a piece and what it became, so that is recorded, and undone with the rest; Jess writes the others as it reads.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    Uuid,
    false,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column


class ImportRow(Base):
    __tablename__ = "imports"
    __table_args__ = (
        CheckConstraint("length(source) BETWEEN 1 AND 200", name="source"),
        CheckConstraint("state IN ('fetching', 'uploading', 'reading', 'ready', 'failed')", name="state"),
        CheckConstraint("(state = 'failed') = (failure IS NOT NULL) AND (failure IS NULL) = (why IS NULL)", name="why"),
        CheckConstraint("(state = 'ready') = (read_at IS NOT NULL)", name="read_at"),
        CheckConstraint("tries >= 0", name="tries"),
        CheckConstraint(
            "going IS NULL OR (going IN ('grouping', 'parts', 'paused', 'stopped', 'done') AND state = 'ready')",
            name="going",
        ),
        CheckConstraint("(stuck IS NULL) = (stuck_why IS NULL) AND go_tries >= 0", name="stuck"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    chat_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("chats.id", ondelete="SET NULL"), index=True)
    # Where it comes from, as you call it: the next dump with this name is compared with this one
    source: Mapped[str] = mapped_column(Text)
    # `uploading`, or `fetching` it from an app (`import_app_models`), then `reading` what is in it, then `ready` or `failed`
    state: Mapped[str] = mapped_column(Text, server_default="uploading")
    failure: Mapped[str | None] = mapped_column(Text)
    why: Mapped[str | None] = mapped_column(Text)
    # The job that reads it, by an id of its own, and until when another leaves it alone
    lease: Mapped[UUID | None] = mapped_column(Uuid)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    tries: Mapped[int] = mapped_column(Integer, server_default="0")
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Going through it (`jess.commands.importing`): `grouping` its pieces, then its `parts`. None: not started
    going: Mapped[str | None] = mapped_column(Text)
    # A short page on all of it, which each part's run is told: a model's words, so someone else's
    page: Mapped[str | None] = mapped_column(Text)
    # The run that groups it, and of its last try, when it failed, why and when it is tried again
    go_run_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("runs.id"))
    stuck: Mapped[str | None] = mapped_column(Text)
    stuck_why: Mapped[str | None] = mapped_column(Text)
    go_tries: Mapped[int] = mapped_column(Integer, server_default="0")
    next_try_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # You asked to delete the dump; its rows stay
    delete_asked: Mapped[bool] = mapped_column(Boolean, server_default=false())
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()


class ImportFile(Base):
    """A file of a dump, as you add it. How much of it is there is the size it has on the disk."""

    __tablename__ = "import_files"
    __table_args__ = (
        CheckConstraint("number > 0 AND size_bytes >= 0", name="counts"),
        CheckConstraint("length(name) BETWEEN 1 AND 1000", name="name"),
    )

    import_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("imports.id"), primary_key=True)
    number: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    name: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    # Of a page read from an app: its id there
    external_id: Mapped[str | None] = mapped_column(Text)


class ImportPiece(Base):
    """One thing in a dump: a file, or a row of a table in one. It outlives the dump."""

    __tablename__ = "import_pieces"
    __table_args__ = (
        CheckConstraint("file > 0 AND row_number > 0", name="numbers"),
        CheckConstraint("row_number IS NOT NULL OR table_name IS NULL", name="row"),
        CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="sha256"),
        CheckConstraint("compared IN ('same', 'changed', 'new', 'refused')", name="compared"),
        CheckConstraint("(compared = 'new') = (earlier_id IS NULL)", name="earlier"),
        # One that holds only secrets has no hash: there is nothing to guess them from
        CheckConstraint("left_out = (sha256 IS NULL) AND left_out = (compared IS NULL)", name="left_out"),
        CheckConstraint(
            "decision IS NULL OR (decision IN ('kept', 'refused', 'left_out') AND NOT left_out)", name="decision"
        ),
        CheckConstraint("(decision IS NOT DISTINCT FROM 'left_out') = (reason IS NOT NULL)", name="reason"),
        CheckConstraint("(decision IS NULL) = (decided_at IS NULL)", name="decided_at"),
        CheckConstraint("num_nulls(became_kind, became_ref, became_version) IN (0, 3)", name="became"),
        Index("ix_import_pieces_import_id_id", "import_id", "id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    import_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("imports.id"))
    # Its number on the disk, and where it was in the dump
    file: Mapped[int] = mapped_column(Integer)
    path: Mapped[str] = mapped_column(Text)
    # Of a row: its table, when the file has several, and where it is there
    table_name: Mapped[str | None] = mapped_column(Text)
    row_number: Mapped[int | None] = mapped_column(Integer)
    # Its id in the tool it comes from: a row's, or a page's that was read from an app
    external_id: Mapped[str | None] = mapped_column(Text)
    media_type: Mapped[str] = mapped_column(Text)
    readable: Mapped[bool] = mapped_column(Boolean)
    # Of its content without its secrets
    sha256: Mapped[str | None] = mapped_column(Text)
    # Where a secret was taken out: `[{"name", "place"}]`, never the secret
    secrets: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, server_default="[]")
    # It holds nothing else, so nobody is asked about it
    left_out: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # What it is beside the same thing in an earlier dump of the source, `earlier_id`
    compared: Mapped[str | None] = mapped_column(Text)
    earlier_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("import_pieces.id"), index=True)
    # The part of the import it is asked about in
    part_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("import_parts.id"), index=True)
    # What was decided, and what it became: carried over from the earlier one while it stays the same
    decision: Mapped[str | None] = mapped_column(Text)
    # Of one that Jess left out: why
    reason: Mapped[str | None] = mapped_column(Text)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    became_kind: Mapped[str | None] = mapped_column(Text)
    became_ref: Mapped[str | None] = mapped_column(Text)
    became_version: Mapped[str | None] = mapped_column(Text)
    # When Jess archived or deleted it where it came from, with your yes
    cleaned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
