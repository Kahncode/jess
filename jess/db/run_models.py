"""
What a run did (tech §2.4): its events in order, the tools it called, and what it read. History, never deleted.

The runs themselves are in `jess.db.time_models`. The executor writes these (`jess.tools.executor`), not commands.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Text, UniqueConstraint, Uuid
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column


class RunEvent(Base):
    """One event of a run, numbered from 1 in the run, so that a stream replays what a client missed (tech §1.16)."""

    __tablename__ = "run_events"
    __table_args__ = (
        UniqueConstraint("run_id", "seq"),
        CheckConstraint("kind IN ('status', 'tool_call', 'tokens', 'restart', 'question', 'read')", name="kind"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    run_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("runs.id"))
    seq: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(Text)
    data: Mapped[dict[str, Any]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = created_at_column()


class ToolCall(Base):
    """A tool a run asked for, also one it wasn't given: what with, and what came of it."""

    __tablename__ = "tool_calls"
    __table_args__ = (
        CheckConstraint("status IN ('running', 'done', 'refused', 'failed')", name="status"),
        CheckConstraint(
            "(status = 'running') = (finished_at IS NULL) AND (status = 'done') = (result IS NOT NULL)"
            " AND (status IN ('refused', 'failed')) = (refusal IS NOT NULL)",
            name="ended",
        ),
        Index("ix_tool_calls_run_id", "run_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    run_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("runs.id"))
    # As the model named it
    tool: Mapped[str] = mapped_column(Text)
    arguments: Mapped[dict[str, Any]] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(Text)
    # In a few words
    result: Mapped[str | None] = mapped_column(Text)
    # The code of what refused or stopped it
    refusal: Mapped[str | None] = mapped_column(Text)
    # What a program it ran printed, for Show work. Maybe someone else's words
    output: Mapped[str | None] = mapped_column(Text)
    # The card it raised for you
    decision_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("decisions.id", ondelete="SET NULL"))
    # The address of the app it opens for you, as code wrote it
    opens: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime] = created_at_column()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RunSource(Base):
    """
    Something of yours a run loaded into its context (tech §1.5): the confidentiality check reads it from M8.

    Not keys: an undo may remove the item or the page, and the copy of a calendar drops events as days go by.
    """

    __tablename__ = "run_sources"
    __table_args__ = (
        UniqueConstraint(
            "run_id",
            "item_id",
            "calendar_id",
            "event_id",
            "page",
            "connection_id",
            "thread_id",
            "source_id",
            "segment_id",
            "file_id",
            name="uq_run_sources_once",
            postgresql_nulls_not_distinct=True,
        ),
        CheckConstraint(
            "(kind = 'item') = (item_id IS NOT NULL) AND (kind = 'event') = (event_id IS NOT NULL)"
            " AND (kind = 'event') = (calendar_id IS NOT NULL)"
            " AND (kind = 'page') = (page IS NOT NULL) AND (kind = 'thread') = (thread_id IS NOT NULL)"
            " AND (kind IN ('thread', 'server', 'file')) = (connection_id IS NOT NULL) AND (kind = 'source') = (source_id IS NOT NULL)"
            " AND (segment_id IS NULL OR kind = 'source') AND (kind = 'file') = (file_id IS NOT NULL)"
            " AND kind IN ('item', 'event', 'page', 'thread', 'source', 'server', 'file')",
            name="kind",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    run_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("runs.id"))
    kind: Mapped[str] = mapped_column(Text)
    item_id: Mapped[UUID | None] = mapped_column(Uuid)
    # The provider's ids
    calendar_id: Mapped[str | None] = mapped_column(Text)
    event_id: Mapped[str | None] = mapped_column(Text)
    # The path of a page of the brain, and those of the projects, and of the people and companies, it is
    # about: itself, and what it links to
    page: Mapped[str | None] = mapped_column(Text)
    projects: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    people: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    # A thread of an account's mail, by the provider's id; the connection alone for what an MCP server answered
    connection_id: Mapped[UUID | None] = mapped_column(Uuid)
    thread_id: Mapped[str | None] = mapped_column(Text)
    # A source and its passage; no passage when it only read its name (tech §2.9)
    source_id: Mapped[UUID | None] = mapped_column(Uuid)
    segment_id: Mapped[UUID | None] = mapped_column(Uuid)
    # A file of an account's Drive, by the provider's id
    file_id: Mapped[str | None] = mapped_column(Text)
    # Someone else may have written its words: it tainted the run
    untrusted: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = created_at_column()


class RunReached(Base):
    """A request a run made from the sandbox, as the proxy reported it (tech §1.4): where to, never what it held."""

    __tablename__ = "run_reached"
    __table_args__ = (
        CheckConstraint("result IN ('reached', 'refused', 'failed')", name="result"),
        Index("ix_run_reached_run_id_at", "run_id", "at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # A plain id: a report that arrives after going back to a time may be of a run that is no longer there
    run_id: Mapped[UUID] = mapped_column(Uuid)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    host: Mapped[str] = mapped_column(Text)
    method: Mapped[str] = mapped_column(Text)
    result: Mapped[str] = mapped_column(Text)
    # What the service answered, or the proxy in its place
    status: Mapped[int] = mapped_column(Integer)
