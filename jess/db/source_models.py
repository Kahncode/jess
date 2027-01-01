"""Sources (tech §2.9): the outside material Jess keeps, its text in segments, and what each segment led to."""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

# Stemmed in each, beside the words as they are: a file says nowhere which language it is in
LANGUAGES = ("simple", "english", "french", "german", "spanish", "italian", "portuguese", "dutch")
SEARCHED = " || ".join(f"to_tsvector('{each}'::regconfig, label || ' ' || text)" for each in LANGUAGES)


class SourceRow(Base):
    """
    One piece of outside material. A snapshot's file is in `sources/`, named by its content (`jess.commands.sources`).

    Always someone else's words. Not recorded by the command layer: undoing its deletion couldn't bring the file back.
    """

    __tablename__ = "sources"
    __table_args__ = (
        UniqueConstraint("user_id", "sha256"),
        UniqueConstraint("connection_id", "external_id"),
        CheckConstraint("kind IN ('document', 'photo', 'recording', 'thread', 'meeting')", name="kind"),
        CheckConstraint("storage IN ('snapshot', 'reference')", name="storage"),
        CheckConstraint(
            "CASE storage WHEN 'snapshot' THEN sha256 IS NOT NULL"
            " ELSE connection_id IS NOT NULL AND external_id IS NOT NULL END",
            name="kept",
        ),
        CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="sha256"),
        CheckConstraint("size_bytes >= 0 AND tries >= 0", name="counts"),
        CheckConstraint("state IN ('waiting', 'failed', 'to_check', 'ready', 'unreadable')", name="state"),
        CheckConstraint(
            "(failure IS NULL) = (why IS NULL) AND (state NOT IN ('failed', 'unreadable') OR failure IS NOT NULL)"
            " AND (state NOT IN ('waiting', 'ready') OR failure IS NULL)",
            name="why",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    kind: Mapped[str] = mapped_column(Text, server_default="document")
    # Copied here, or linked to at its provider
    storage: Mapped[str] = mapped_column(Text, server_default="snapshot")
    # Of an account, or of a connected service. A plain id: what was taken from an account's thread stays once the account is removed, and is its own again if that is undone
    connection_id: Mapped[UUID | None] = mapped_column(Uuid)
    external_id: Mapped[str | None] = mapped_column(Text)
    sha256: Mapped[str | None] = mapped_column(Text)
    # As whoever made it called it: someone else's words too
    name: Mapped[str] = mapped_column(Text)
    # From its content, never from its name
    media_type: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    space_id: Mapped[UUID | None] = mapped_column(Uuid)
    # Of one that is only linked, its page at its provider, but a thread's, which its account gives
    link: Mapped[str | None] = mapped_column(Text)
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # `waiting` to be read, `failed` to be, `to_check` for orders, `ready` to be found, `unreadable`: of another kind
    state: Mapped[str] = mapped_column(Text)
    failure: Mapped[str | None] = mapped_column(Text)
    why: Mapped[str | None] = mapped_column(Text)
    tries: Mapped[int] = mapped_column(Integer, server_default="0")
    # None once failed: trying again by itself would change nothing
    next_try_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # What a model wrote down of each picture or piece of sound so far: another try pays for the rest only
    heard: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    # The run that reads it
    run_id: Mapped[UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = created_at_column()

    @property
    def linked(self) -> bool:
        return self.storage == "reference"


class KeptFile(Base):
    """A file a run kept with a task: one it made, or one of the same content that was there."""

    __tablename__ = "kept_files"
    __table_args__ = (UniqueConstraint("source_id", "item_id"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    source_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("sources.id", ondelete="CASCADE"))
    item_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("items.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = created_at_column()


class SourceSegment(Base):
    """
    A passage of a source's text, by the characters it spans: what a search finds, and what a link leads to.

    Cut by length until the source is split by topic: none then holds words of two topics, but for a sentence that is
    about both. A thread is only linked (`storage`), so of its topics a segment keeps where they are, the hash of the
    words there, and the excerpt alone as its `text`.
    """

    __tablename__ = "source_segments"
    __table_args__ = (
        UniqueConstraint("source_id", "position"),
        CheckConstraint('"start" >= 0 AND "end" > "start"', name="span"),
        CheckConstraint(
            "classification IN ('nothing', 'fact', 'your_task', 'jess_task', 'you_promised', 'they_promised', 'offer',"
            " 'reference')",
            name="classification",
        ),
        CheckConstraint("(part IS NULL) = (digest IS NULL)", name="linked"),
        Index("ix_source_segments_search", "search", postgresql_using="gin"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    source_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("sources.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    # Where it is, as its reader would say: "Page 3"
    label: Mapped[str] = mapped_column(Text)
    start: Mapped[int] = mapped_column(Integer)
    end: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    # Of one that is only linked: the email, by the provider's id, or `notes` for those of a meeting, whose text `start` and `end` count in, and the hash of the words there
    part: Mapped[str | None] = mapped_column(Text)
    digest: Mapped[str | None] = mapped_column(Text)
    summary: Mapped[str | None] = mapped_column(Text)
    classification: Mapped[str | None] = mapped_column(Text)
    project_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("items.id", ondelete="SET NULL"), index=True)
    person_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("people.id", ondelete="SET NULL"), index=True)
    search: Mapped[Any] = mapped_column(TSVECTOR, Computed(SEARCHED, persisted=True), deferred=True)


class SourceReview(Base):
    """
    The going through of a source (features §5b): where it is, and the capture whose one card shows what was found.

    No command writes it. Its own trigger writes the live events, as the source's.
    """

    __tablename__ = "source_reviews"
    __table_args__ = (
        CheckConstraint("state IN ('waiting', 'failed', 'done')", name="state"),
        CheckConstraint("(state = 'failed') = (failure IS NOT NULL) AND (failure IS NULL) = (why IS NULL)", name="why"),
        CheckConstraint("tries >= 0", name="tries"),
        CheckConstraint("num_nulls(thread_emails, thread_first_at, thread_last_at) IN (0, 3)", name="thread_read"),
    )

    source_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("sources.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    capture_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("captures.id", ondelete="SET NULL"), index=True)
    # `waiting` for its run, `failed` for now or for good, `done`
    state: Mapped[str] = mapped_column(Text)
    failure: Mapped[str | None] = mapped_column(Text)
    why: Mapped[str | None] = mapped_column(Text)
    tries: Mapped[int] = mapped_column(Integer, server_default="0")
    next_try_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The emails of a thread gone through already, by the provider's ids: the next time is about the others. Of a
    # meeting's notes that are only linked, the hash of the text: as long as it is the same, there is nothing new
    emails: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    # The thread as its last run read it: how many emails, and when the first and the last came. NULL: none ended, or it
    # is a document
    thread_emails: Mapped[int | None] = mapped_column(Integer)
    thread_first_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    thread_last_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # You put the label "Jess" on the thread: it is gone through again when it grows, while the label is there
    labelled: Mapped[bool] = mapped_column(Boolean, server_default="false")
    # Asked for again while it was under way, as when an email came: it goes again once that ends. True: for the label
    # alone. NULL: it wasn't
    again_labelled: Mapped[bool | None] = mapped_column(Boolean)
    run_id: Mapped[UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = created_at_column()


class SourceLink(Base):
    """What a segment led to: an item or a page of the brain, with the words the link relies on."""

    __tablename__ = "source_links"
    __table_args__ = (
        UniqueConstraint("segment_id", "item_id", "page", "relation", postgresql_nulls_not_distinct=True),
        CheckConstraint("num_nonnulls(item_id, page) = 1", name="target"),
        CheckConstraint("relation IN ('created', 'updated', 'evidence')", name="relation"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    segment_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("source_segments.id", ondelete="CASCADE"))
    item_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("items.id"), index=True)
    # The path of a page of the brain
    page: Mapped[str | None] = mapped_column(Text)
    relation: Mapped[str] = mapped_column(Text)
    excerpt: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
