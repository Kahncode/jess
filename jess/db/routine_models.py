"""
Routines made of parts (tech §3.13, D156, D165): what each part is, and what each run of one showed.

- `made_routines`, `routine_parts`: yours, written by commands. Once it is on, it is also a row of `routines`
  (`jess.db.time_models`), under the name `routines.r<the routine's id>`.
- `routine_runs`, `routine_run_parts`: what a run showed, as it was then. History, like the run itself.
- `routine_watches`, `routine_events`: from when each that starts on an event looks for one, and those it found. The
  engine's own, as wakes are.
"""

from datetime import date, datetime, time
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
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
MIN_LENGTH, MAX_LENGTH = 15, 480
FOLLOWS = "('first_window', 'work_end', 'work_week_end', 'quarter_end')"
NEW_PAGES = "('each_time', 'each_week')"
EVENTS = "('new_mail', 'file_added', 'meeting_ended', 'condition')"
ROUTINE_CHECKS = {
    "shipped": "shipped IN ('brief', 'wrap', 'send_list', 'weekly_review', 'goals_review', 'return_briefing')",
    "name": f"name = btrim(name) AND length(name) BETWEEN 1 AND {NAME_LENGTH}",
    "follows": f"follows IN {FOLLOWS}",
    # It follows your hours, or runs at a time you set, or starts on an event
    "time": "num_nonnulls(follows, at, event) = 1 AND (at IS NULL) = (days IS NULL) AND (at IS NOT NULL OR NOT monthly)",
    "event": f"event IN {EVENTS} AND (event IS NOT NULL OR num_nonnulls(event_who, event_project_id) = 0)"
    " AND (event_calendar_id IS NULL OR event IS NOT DISTINCT FROM 'meeting_ended')"
    " AND (event = 'condition') = (event_condition IS NOT NULL)",
    "rhythm": "NOT (monthly AND quarterly) AND (at IS NOT NULL OR NOT quarterly)",
    # Kept for a review in your calendar
    "length": f"length_min BETWEEN {MIN_LENGTH} AND {MAX_LENGTH}"
    " AND (length_min IS NOT NULL) = (shipped IS NOT NULL AND shipped IN ('weekly_review', 'goals_review'))",
    "days": "cardinality(days) BETWEEN 1 AND 7 AND days <@ ARRAY[0, 1, 2, 3, 4, 5, 6]::smallint[]",
}
PART_CHECKS = {
    "name": f"name = btrim(name) AND length(name) BETWEEN 1 AND {NAME_LENGTH}",
    # Built in, a script or a skill, with its settings; or your own, with its name and your words
    "own": "num_nonnulls(kind, words, script, skill) = 1 AND (kind IS NULL OR name IS NULL)"
    " AND (words IS NULL OR name IS NOT NULL) AND (words IS NULL) = (settings IS NOT NULL)",
    "words": f"length(words) BETWEEN 1 AND {WORDS_LENGTH}",
    "page": f"(page_id IS NULL OR words IS NOT NULL) AND (new_page IS NULL OR page_id IS NOT NULL) AND new_page IN {NEW_PAGES}",
}
SHOWN_CHECKS = {
    "state": "state IN ('shown', 'nothing', 'failed', 'yours', 'next')",
    "new_page": f"new_page IN {NEW_PAGES}",
}


def _checks(checks: dict[str, str]) -> tuple[CheckConstraint, ...]:
    return tuple(CheckConstraint(check, name=name) for name, check in checks.items())


class MadeRoutine(Base):
    __tablename__ = "made_routines"
    __table_args__ = (*_checks(ROUTINE_CHECKS), UniqueConstraint("user_id", "shipped"))

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    name: Mapped[str] = mapped_column(Text)
    # Which of those Jess ships (`jess.commands.routines.shipped`); None: your own
    shipped: Mapped[str | None] = mapped_column(Text)
    # You answer it: a part of your own is a chat. Otherwise it ends in a few lines
    answered: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # What of your hours it follows; None: a time you set, on days (0 is Monday)
    follows: Mapped[str | None] = mapped_column(Text)
    at: Mapped[time | None] = mapped_column(Time)
    days: Mapped[list[int] | None] = mapped_column(ARRAY(SmallInteger))
    # Only the first of its days in each month
    monthly: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # Only the first of them in the last week of each quarter
    quarterly: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # How long the Jess calendar keeps for a review
    length_min: Mapped[int | None] = mapped_column(Integer)
    # What starts it; None: a time does
    event: Mapped[str | None] = mapped_column(Text)
    # Only from, or with, someone: a name, a company, an address, or what the title says
    event_who: Mapped[str | None] = mapped_column(Text)
    # Only from, or with, the people of a project. Not a key: undo may remove the project, and nothing then starts it
    event_project_id: Mapped[UUID | None] = mapped_column(Uuid)
    # Only the meetings of one calendar. Not a key either
    event_calendar_id: Mapped[UUID | None] = mapped_column(Uuid)
    # Of a condition: what its check reads, as `jess.commands.conditions` names it
    event_condition: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # Asked for in a chat: once it ran, a card shows you what it gave, and it goes on with your yes
    asked: Mapped[bool] = mapped_column(Boolean, server_default=false())
    created_at: Mapped[datetime] = created_at_column()


class RoutinePart(Base):
    __tablename__ = "routine_parts"
    __table_args__ = (*_checks(PART_CHECKS), Index("ix_routine_parts_routine_id", "routine_id"))

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    routine_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("made_routines.id"))
    position: Mapped[int] = mapped_column(Integer)
    is_on: Mapped[bool] = mapped_column(Boolean, server_default=true())
    # The name code registered it under (`jess.commands.routines.kinds`); None: your own
    kind: Mapped[str | None] = mapped_column(Text)
    # Typed by the kind, which validates them
    settings: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    name: Mapped[str | None] = mapped_column(Text)
    words: Mapped[str | None] = mapped_column(Text)
    # The one of the library it runs, or the skill it follows, by its name
    script: Mapped[str | None] = mapped_column(Text)
    skill: Mapped[str | None] = mapped_column(Text, index=True)
    # The brain page to keep it on, or the template of its new pages. Not a key: undo brings a deleted page back
    page_id: Mapped[UUID | None] = mapped_column(Uuid)
    # None: on the page itself
    new_page: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()


class RoutineRun(Base):
    """A run of a routine. The routine may have changed since, or be gone."""

    __tablename__ = "routine_runs"
    __table_args__ = (
        Index("ix_routine_runs_routine_id", "routine_id"),
        Index("ix_routine_runs_wording_run_id", "wording_run_id"),
    )

    run_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("runs.id"), primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    routine_id: Mapped[UUID] = mapped_column(Uuid)
    name: Mapped[str] = mapped_column(Text)
    # What a model wrote from the rows; None: the rows alone
    lines: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    # The run that writes them, when there are rows
    wording_run_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("runs.id"))
    # In one you answer, the part you stopped at (`routine_run_parts.id`). None: you didn't start
    at_part_id: Mapped[UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = created_at_column()


class RoutineRunPart(Base):
    """A part as the run had it: what it is, and what it showed."""

    __tablename__ = "routine_run_parts"
    __table_args__ = (
        *_checks(SHOWN_CHECKS),
        UniqueConstraint("run_id", "position"),
        Index("ix_routine_run_parts_part_id", "part_id"),
        Index("ix_routine_run_parts_part_run_id", "part_run_id"),
        Index("ix_routine_run_parts_chat_id", "chat_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    run_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("routine_runs.run_id"))
    part_id: Mapped[UUID] = mapped_column(Uuid)
    position: Mapped[int] = mapped_column(Integer)
    # The built-in one it was; None: your own
    kind: Mapped[str | None] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    # `yours`: one with a run or a chat, which says the rest. `next`: its run waits for the parts before it
    state: Mapped[str] = mapped_column(Text)
    rows: Mapped[list[Any]] = mapped_column(JSONB)
    problem: Mapped[str | None] = mapped_column(Text)
    # Of your own part
    words: Mapped[str | None] = mapped_column(Text)
    # Of a script or a skill: which, and its settings
    script: Mapped[str | None] = mapped_column(Text)
    skill: Mapped[str | None] = mapped_column(Text)
    settings: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    # What the script gave, typed as it declares, for the parts after it
    gave: Mapped[Any | None] = mapped_column(JSONB(none_as_null=True))
    template_id: Mapped[UUID | None] = mapped_column(Uuid)
    new_page: Mapped[str | None] = mapped_column(Text)
    # The page it is kept on, once something was, and the week it is for (its Monday)
    page_id: Mapped[UUID | None] = mapped_column(Uuid)
    page_week: Mapped[date | None] = mapped_column(Date)
    # What does it: the last of its runs, or its chat until you delete it
    part_run_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("runs.id"))
    chat_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("chats.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = created_at_column()


class RoutineWatch(Base):
    """What a routine that starts on an event looked at. It never starts on what came before `since`."""

    __tablename__ = "routine_watches"

    routine_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("made_routines.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # When it was turned on, or its pause or its last change ended
    since: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # What it starts on, as it was then: changed, it looks from now on
    watches: Mapped[str] = mapped_column(Text)
    # Of a condition: what its check saw last
    state: Mapped[str | None] = mapped_column(Text)


class RoutineEvent(Base):
    """Something that happened, once for each routine it starts, and the run that took it."""

    __tablename__ = "routine_events"
    __table_args__ = (
        UniqueConstraint("routine_id", "key"),
        Index("ix_routine_events_run_id", "run_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    routine_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("made_routines.id", ondelete="CASCADE"))
    # Which one it is: found again, it is the same
    key: Mapped[str] = mapped_column(Text)
    # What a part is told of it, as a row (`jess.commands.routines.kinds.PartRow`)
    row: Mapped[dict[str, Any]] = mapped_column(JSONB)
    run_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("runs.id"))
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
