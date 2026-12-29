"""
Rituals (tech §3.13, D156): a routine made of parts, what each part is, and what each run of it showed.

- `rituals`, `ritual_parts`: yours, written by commands. The routine itself is a row of `routines` once it is on
  (`jess.db.time_models`), under the name `rituals.r<the ritual's id>`.
- `ritual_runs`, `ritual_run_parts`: what a run showed, as it was then. History, like the run itself.
"""

from datetime import date, datetime, time
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    Text,
    Time,
    UniqueConstraint,
    Uuid,
    false,
    true,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

NAME_LENGTH, WORDS_LENGTH = 100, 4000
FOLLOWS = "('first_window', 'work_end', 'work_week_end')"
NEW_PAGES = "('each_time', 'each_week')"
RITUAL_CHECKS = {
    "shipped": "shipped IN ('brief', 'wrap', 'send_list', 'weekly_review')",
    "name": f"name = btrim(name) AND length(name) BETWEEN 1 AND {NAME_LENGTH}",
    "follows": f"follows IN {FOLLOWS}",
    "time": "(follows IS NULL) = (at IS NOT NULL) AND (at IS NULL) = (days IS NULL) AND (at IS NOT NULL OR NOT monthly)",
    "days": "cardinality(days) BETWEEN 1 AND 7 AND days <@ ARRAY[0, 1, 2, 3, 4, 5, 6]::smallint[]",
}
PART_CHECKS = {
    "name": f"name = btrim(name) AND length(name) BETWEEN 1 AND {NAME_LENGTH}",
    # Built in, with its settings; or your own, with its name and your words
    "own": "(kind IS NULL) = (words IS NOT NULL) AND (kind IS NULL) = (name IS NOT NULL)"
    " AND (kind IS NULL) = (settings IS NULL)",
    "words": f"length(words) BETWEEN 1 AND {WORDS_LENGTH}",
    "page": f"(page_id IS NULL OR kind IS NULL) AND (new_page IS NULL OR page_id IS NOT NULL) AND new_page IN {NEW_PAGES}",
}
SHOWN_CHECKS = {
    "state": "state IN ('shown', 'nothing', 'failed', 'yours')",
    "new_page": f"new_page IN {NEW_PAGES}",
}


def _checks(checks: dict[str, str]) -> tuple[CheckConstraint, ...]:
    return tuple(CheckConstraint(check, name=name) for name, check in checks.items())


class Ritual(Base):
    __tablename__ = "rituals"
    __table_args__ = (*_checks(RITUAL_CHECKS), UniqueConstraint("user_id", "shipped"))

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    name: Mapped[str] = mapped_column(Text)
    # Which of those Jess ships (`jess.commands.rituals.shipped`); None: your own
    shipped: Mapped[str | None] = mapped_column(Text)
    # You answer it: a part of your own is a chat. Otherwise it ends in a few lines
    answered: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # What of your hours it follows; None: a time you set, on days (0 is Monday)
    follows: Mapped[str | None] = mapped_column(Text)
    at: Mapped[time | None] = mapped_column(Time)
    days: Mapped[list[int] | None] = mapped_column(ARRAY(SmallInteger))
    # Only the first of its days in each month
    monthly: Mapped[bool] = mapped_column(Boolean, server_default=false())
    created_at: Mapped[datetime] = created_at_column()


class RitualPart(Base):
    __tablename__ = "ritual_parts"
    __table_args__ = (*_checks(PART_CHECKS), Index("ix_ritual_parts_ritual_id", "ritual_id"))

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    ritual_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("rituals.id"))
    position: Mapped[int] = mapped_column(Integer)
    is_on: Mapped[bool] = mapped_column(Boolean, server_default=true())
    # The name code registered it under (`jess.commands.rituals.kinds`); None: your own
    kind: Mapped[str | None] = mapped_column(Text)
    # Typed by the kind, which validates them
    settings: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    name: Mapped[str | None] = mapped_column(Text)
    words: Mapped[str | None] = mapped_column(Text)
    # The brain page to keep it on, or the template of its new pages. Not a key: undo brings a deleted page back
    page_id: Mapped[UUID | None] = mapped_column(Uuid)
    # None: on the page itself
    new_page: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()


class RitualRun(Base):
    """A run of a ritual. The ritual may have changed since, or be gone."""

    __tablename__ = "ritual_runs"
    __table_args__ = (
        Index("ix_ritual_runs_ritual_id", "ritual_id"),
        Index("ix_ritual_runs_wording_run_id", "wording_run_id"),
    )

    run_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("runs.id"), primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    ritual_id: Mapped[UUID] = mapped_column(Uuid)
    name: Mapped[str] = mapped_column(Text)
    # What a model wrote from the rows; None: the rows alone
    lines: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    # The run that writes them, when there are rows
    wording_run_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("runs.id"))
    # In one you answer, the part you stopped at (`ritual_run_parts.id`). None: you didn't start
    at_part_id: Mapped[UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = created_at_column()


class RitualRunPart(Base):
    """A part as the run had it: what it is, and what it showed."""

    __tablename__ = "ritual_run_parts"
    __table_args__ = (
        *_checks(SHOWN_CHECKS),
        UniqueConstraint("run_id", "position"),
        Index("ix_ritual_run_parts_part_id", "part_id"),
        Index("ix_ritual_run_parts_part_run_id", "part_run_id"),
        Index("ix_ritual_run_parts_chat_id", "chat_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    run_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("ritual_runs.run_id"))
    part_id: Mapped[UUID] = mapped_column(Uuid)
    position: Mapped[int] = mapped_column(Integer)
    # The built-in one it was; None: your own
    kind: Mapped[str | None] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    # `yours`: a part of your own, whose run or chat says the rest
    state: Mapped[str] = mapped_column(Text)
    rows: Mapped[list[Any]] = mapped_column(JSONB)
    problem: Mapped[str | None] = mapped_column(Text)
    # Of your own part
    words: Mapped[str | None] = mapped_column(Text)
    template_id: Mapped[UUID | None] = mapped_column(Uuid)
    new_page: Mapped[str | None] = mapped_column(Text)
    # The page it is kept on, once something was, and the week it is for (its Monday)
    page_id: Mapped[UUID | None] = mapped_column(Uuid)
    page_week: Mapped[date | None] = mapped_column(Date)
    # What does it: the last of its runs, or its chat until you delete it
    part_run_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("runs.id"))
    chat_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("chats.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created_at_column()


class SendListLeft(Base):
    """A message you opened to send, or skipped: it is never on the send list again. Written by commands."""

    __tablename__ = "send_list_left"
    __table_args__ = (UniqueConstraint("decision_id"), CheckConstraint("how IN ('opened', 'skipped')", name="how"))

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    decision_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("decisions.id"))
    how: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
