"""
Skills (tech §4.6): a written way of doing what code can't decide, as the command layer last left them.

- `skills`: each one, with what its files hold in use. Its files are in the data repository, under `skills/prose/`.
- `skill_checks`: each version whose recorded example was checked, and whether it passed.
- `skill_uses`: each run that read one, what became of it, and so when it was last used and which routines use it.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Text, UniqueConstraint, Uuid, false
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

_DIGEST = "~ '^[0-9a-f]{64}$'"
_NAME = "~ '^[a-z0-9][a-z0-9-]{0,63}$'"
SKILL_CHECKS = {
    "name": f"name {_NAME}",
    # In use, not in use with why, one of Jess's that you removed, which isn't added again, or part of another
    "somewhere": "num_nonnulls(text, problem, shipped_text, merged_into) > 0",
    "merged": f"merged_into IS NULL OR (merged_into {_NAME} AND merged_into <> name AND text IS NULL)",
    "in_use": "(text IS NULL) = (description IS NULL) AND (text IS NOT NULL OR example IS NULL)",
    "problem": f"(problem IS NULL) = (seen IS NULL) AND seen {_DIGEST}",
    "shipped": "shipped_text IS NOT NULL OR shipped_example IS NULL",
}


class SkillRow(Base):
    __tablename__ = "skills"
    __table_args__ = (
        UniqueConstraint("user_id", "name"),
        *(CheckConstraint(check, name=name) for name, check in SKILL_CHECKS.items()),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    name: Mapped[str] = mapped_column(Text)
    # Its `SKILL.md` and `example.json` in use. None: none is
    text: Mapped[str | None] = mapped_column(Text)
    example: Mapped[str | None] = mapped_column(Text)
    # What the text says of itself: when to use it, the scripts it calls, the one space it is for
    description: Mapped[str | None] = mapped_column(Text)
    scripts: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    space_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("spaces.id"))
    # Your change by hand that isn't in use: why, and which version of the folder it is
    problem: Mapped[str | None] = mapped_column(Text)
    seen: Mapped[str | None] = mapped_column(Text)
    # You keep it in the index, however long nothing uses it
    pinned: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # Only you change it: neither Jess nor a release does
    locked: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # When you last took it out of those parked: it counts as used then
    brought_back_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The skill it became part of, which is read in its place. None: it didn't
    merged_into: Mapped[str | None] = mapped_column(Text)
    # The version of Jess's own it started from. None: it isn't one of Jess's
    shipped_text: Mapped[str | None] = mapped_column(Text)
    shipped_example: Mapped[str | None] = mapped_column(Text)
    # When what is in use last changed
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SkillCheck(Base):
    """History of the checks, written by them alone: bookkeeping, in no change set."""

    __tablename__ = "skill_checks"
    __table_args__ = (UniqueConstraint("user_id", "digest"), CheckConstraint(f"digest {_DIGEST}", name="digest"))

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # Of the text and its example (`jess.skills.written.Content.digest`)
    digest: Mapped[str] = mapped_column(Text)
    passed: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = created_at_column()


class SkillUse(Base):
    """History, like the run itself: a skill it read, by its name, which outlasts it."""

    __tablename__ = "skill_uses"
    __table_args__ = (
        CheckConstraint(f"skill {_NAME}", name="skill"),
        CheckConstraint(f"digest {_DIGEST} AND seen {_DIGEST}", name="digest"),
        Index("ix_skill_uses_skill", "user_id", "skill", "created_at"),
    )

    run_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("runs.id"), primary_key=True)
    skill: Mapped[str] = mapped_column(Text, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # The version in use as the run last read it, and your change by hand beside it, which a run never writes over unseen
    digest: Mapped[str | None] = mapped_column(Text)
    seen: Mapped[str | None] = mapped_column(Text)
    # The routine whose run it is, or whose chat
    routine: Mapped[str | None] = mapped_column(Text)
    # It tried again after you corrected the run before it: that it ended proves nothing yet
    retry: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # Your words, once you said that what it gave is wrong
    corrected: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
