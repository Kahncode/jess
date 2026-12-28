"""
The brain's pages (tech §6.2), as the command layer last left them, and what is kept of their facts.

Where those that runs wrote come from, and which contradict each other; with each page as the weekly tidying last saw it.

The files are the record, in the data repository. A page's row holds no text, for undo and Activity alone: its version is
the id git gives the page's content, which the repository's history keeps.
"""

from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Text, UniqueConstraint, Uuid, false
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, user_id_column


class BrainPage(Base):
    __tablename__ = "brain_pages"
    __table_args__ = (
        UniqueConstraint("user_id", "path"),
        CheckConstraint("length(path) BETWEEN 1 AND 500", name="path"),
        CheckConstraint("version ~ '^[0-9a-f]{40}$'", name="version"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # In `brain/`: "companies/Contoso.md"
    path: Mapped[str] = mapped_column(Text)
    version: Mapped[str] = mapped_column(Text)


class FactSource(Base):
    """
    Where a fact a run wrote comes from: kept beside the pages, never shown nor loaded by default (features §16).

    Not the fact's words: `digest` is their hash, so a forgotten fact is nowhere here either.
    """

    __tablename__ = "fact_sources"
    __table_args__ = (
        UniqueConstraint("user_id", "path", "digest"),
        CheckConstraint("length(path) BETWEEN 1 AND 500", name="path"),
        CheckConstraint("digest ~ '^[0-9a-f]{64}$'", name="digest"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    path: Mapped[str] = mapped_column(Text)
    digest: Mapped[str] = mapped_column(Text)
    # Its taint says whether it had read someone else's words
    run_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("runs.id"))
    # The message of yours that says it, for a fact you said. Not a key: a deleted chat takes its messages along
    message_id: Mapped[UUID | None] = mapped_column(Uuid)


class FactConflict(Base):
    """
    Two facts of a page that contradict each other, by the hashes of their texts, as in `fact_sources`.

    Kept once `settled`, by an answer or a dismissal, so the same two never ask again.
    """

    __tablename__ = "fact_conflicts"
    __table_args__ = (
        UniqueConstraint("page_id", "one", "other"),
        CheckConstraint("one ~ '^[0-9a-f]{64}$' AND other ~ '^[0-9a-f]{64}$' AND one <> other", name="facts"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    page_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("brain_pages.id"))
    one: Mapped[str] = mapped_column(Text)
    other: Mapped[str] = mapped_column(Text)
    settled: Mapped[bool] = mapped_column(Boolean, server_default=false())


class TidiedPage(Base):
    """A page as the weekly tidying last looked at it (`jess.commands.tidying`): bookkeeping, which goes with the page."""

    __tablename__ = "tidied_pages"
    __table_args__ = (CheckConstraint("digest ~ '^[0-9a-f]{64}$'", name="digest"),)

    page_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("brain_pages.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # Of its version and of its links to nothing
    digest: Mapped[str] = mapped_column(Text)
