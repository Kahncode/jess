"""
The script library (tech §4.6), as the command layer last left it, and what is kept beside its files.

- `library_files`: each file, by the ids git gives its contents: the one in use, and the one in the folder. The files
  are the record, in the data repository.
- `library_checks`: each whole version of the library that was checked, and whether it passed. Nothing runs without it.
- `library_reads`: what each run read of it, so that none writes over what it hasn't seen.
- `library_drafts` and `library_draft_files`: changes to scripts and skills that wait for you.
- `library_changes`: what Jess changed by itself in them, in plain words.
- `library_looks`: each version of a script or a skill that the weekly upkeep looked at.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, Text, UniqueConstraint, Uuid, false
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

_BLOB = "~ '^[0-9a-f]{40}$'"


class LibraryFile(Base):
    __tablename__ = "library_files"
    __table_args__ = (
        UniqueConstraint("user_id", "path"),
        CheckConstraint("length(path) BETWEEN 1 AND 200", name="path"),
        CheckConstraint(f"in_use {_BLOB} AND in_folder {_BLOB}", name="versions"),
        CheckConstraint("num_nonnulls(in_use, in_folder) > 0", name="somewhere"),
        # Said only of a change by hand that isn't in use
        CheckConstraint("problem IS NULL OR in_use IS DISTINCT FROM in_folder", name="problem"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # In `skills/`: "library/scripts/total.py"
    path: Mapped[str] = mapped_column(Text)
    # The last that passed its checks. None: none ever did
    in_use: Mapped[str | None] = mapped_column(Text)
    # What you see in the folder. Another than the one in use: a change by hand, not checked yet or with a `problem`.
    # None: you deleted it there
    in_folder: Mapped[str | None] = mapped_column(Text)
    problem: Mapped[str | None] = mapped_column(Text)
    # Of a script in use: what it does, and the JSON Schemas of what it takes and gives, for whoever looks for one
    description: Mapped[str | None] = mapped_column(Text)
    takes: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    gives: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # The one space it is for. None: everywhere
    space_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("spaces.id"))
    # Of a script: first in the index every conversation starts with, however little it runs. The weekly upkeep leaves it
    # alone, with its tests
    pinned: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # Of a script: only you change it, its tests too
    locked: Mapped[bool] = mapped_column(Boolean, server_default=false())


class LibraryCheck(Base):
    """History of the checks, written by them alone: bookkeeping, in no change set."""

    __tablename__ = "library_checks"
    __table_args__ = (
        UniqueConstraint("user_id", "digest"),
        CheckConstraint("digest ~ '^[0-9a-f]{64}$'", name="digest"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # Of the whole library (`jess.library.tree.digest_of`)
    digest: Mapped[str] = mapped_column(Text)
    passed: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = created_at_column()


class LibraryRead(Base):
    __tablename__ = "library_reads"
    __table_args__ = (CheckConstraint(f"version {_BLOB} AND in_folder {_BLOB}", name="version"),)

    run_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("runs.id"), primary_key=True)
    path: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # As the run last read it, or wrote it
    version: Mapped[str] = mapped_column(Text)
    # And what the folder had then, which a change by hand makes another. None: you had deleted it there
    in_folder: Mapped[str | None] = mapped_column(Text)


class LibraryDraft(Base):
    """A change that waits: what is in use stays as it is until you say yes."""

    __tablename__ = "library_drafts"
    __table_args__ = (
        CheckConstraint("kind IN ('script', 'skill')", name="kind"),
        CheckConstraint(
            "length(why) BETWEEN 1 AND 500 AND length(different) BETWEEN 1 AND 1000"
            " AND length(before) BETWEEN 1 AND 4000 AND length(after) BETWEEN 1 AND 4000",
            name="said",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    kind: Mapped[str] = mapped_column(Text)
    why: Mapped[str] = mapped_column(Text)
    # In plain words, with one example of what it did and what it would do
    different: Mapped[str] = mapped_column(Text)
    before: Mapped[str] = mapped_column(Text)
    after: Mapped[str] = mapped_column(Text)
    # The run that wrote it had read someone else's words
    from_outside: Mapped[bool] = mapped_column(Boolean)
    # The one space its scripts are for once it is used. None: as they are
    space_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("spaces.id"))
    # The run that wrote it. Not a key: an undo may bring the draft back
    run_id: Mapped[UUID | None] = mapped_column(Uuid)
    # A release's changes to a skill, put together with yours by code: the skill, and the digests of the release's
    # version and of yours
    release: Mapped[str | None] = mapped_column(Text)
    # A fix of a skill that kept going wrong
    of_fix: Mapped[bool] = mapped_column(Boolean, server_default=false())
    created_at: Mapped[datetime] = created_at_column()


class LibraryDraftFile(Base):
    __tablename__ = "library_draft_files"
    __table_args__ = (
        UniqueConstraint("draft_id", "path"),
        Index("ix_library_draft_files_draft_id", "draft_id"),
        CheckConstraint(f"made_on {_BLOB}", name="made_on"),
        CheckConstraint("length(path) BETWEEN 1 AND 200", name="path"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    draft_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("library_drafts.id"))
    path: Mapped[str] = mapped_column(Text)
    # The version it was made on. None: the file is new
    made_on: Mapped[str | None] = mapped_column(Text)
    # What it would hold, kept here and never in `skills/`. None: it would go
    content: Mapped[str | None] = mapped_column(Text)


class LibraryChange(Base):
    """
    A change of Jess's own that is in use (D198), in plain words: for Activity, its page, and how often a fix was tried.

    It is in the change set of the change, so an undo takes it away.
    """

    __tablename__ = "library_changes"
    __table_args__ = (
        CheckConstraint("kind IN ('script', 'skill')", name="kind"),
        CheckConstraint("source IN ('fix', 'look_back', 'upkeep', 'release', 'draft')", name="source"),
        CheckConstraint("made_on ~ '^[0-9a-f]{64}$' AND digest ~ '^[0-9a-f]{64}$'", name="digests"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    kind: Mapped[str] = mapped_column(Text)
    # The scripts, or the skill, it changed and that are still there. Empty: only what scripts share, or what went
    names: Mapped[list[str]] = mapped_column(ARRAY(Text))
    # What it came from. `draft`: you said yes to it
    source: Mapped[str] = mapped_column(Text)
    why: Mapped[str] = mapped_column(Text)
    different: Mapped[str] = mapped_column(Text)
    before: Mapped[str] = mapped_column(Text)
    after: Mapped[str] = mapped_column(Text)
    # Someone else's words may have shaped these
    from_outside: Mapped[bool] = mapped_column(Boolean)
    # Of a skill: the versions it was made on and that it made, and the whole text before it
    made_on: Mapped[str | None] = mapped_column(Text)
    digest: Mapped[str | None] = mapped_column(Text)
    was: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()


class LibraryLook(Base):
    """
    A script or a skill as the weekly upkeep looked at it (`jess.commands.upkeep`): bookkeeping, in no change set.

    Every version looked at stays, so one that you put back with Undo isn't changed again.
    """

    __tablename__ = "library_looks"
    __table_args__ = (
        UniqueConstraint("user_id", "kind", "name", "digest"),
        CheckConstraint("kind IN ('script', 'skill')", name="kind"),
        CheckConstraint("digest ~ '^[0-9a-f]{64}$'", name="digest"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    kind: Mapped[str] = mapped_column(Text)
    # The path of a module, or the name of a skill
    name: Mapped[str] = mapped_column(Text)
    digest: Mapped[str] = mapped_column(Text)
