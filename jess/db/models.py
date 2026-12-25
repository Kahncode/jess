"""
The tables, as SQLAlchemy models. The migrations create them; a test checks the two agree.

Items and their side tables are in `jess.db.item_models`, decision cards in `jess.db.decision_models`, the
onboarding's progress in `jess.db.onboarding_models`, planning's in `jess.db.planning_models`, your windows and scheduling
rules in `jess.db.scheduling_models`, models and what they cost in `jess.db.model_models`, the soul file in
`jess.db.agreement_models`, repeating series in `jess.db.series_models`, conditions and reminders in `jess.db.reminder_models`, updates in
`jess.db.update_models`, going back in `jess.db.go_back_models`, the secret inventory in `jess.db.secret_models`, connected accounts in
`jess.db.connection_models`, what Jess writes in their calendars in `jess.db.calendar_write_models`.
Every table of user data has a `user_id`, under row-level security (`jess.db.user`). The command layer's trigger records
those commands write (`jess.commands`); the rest are in `jess.db.user.BOOKKEEPING_TABLES`.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    Text,
    UniqueConstraint,
    Uuid,
    false,
    func,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from jess.db import agreement_models, model_models  # noqa: F401 - so `Base.metadata` holds every table
from jess.db.access_tables import Passkey, PasskeyChallenge, SetupCode, SignInSession
from jess.db.backup_models import BackupCleanup, RestoreTest
from jess.db.base import NAMING_CONVENTION, Base, created_at_column, user_id_column
from jess.db.calendar_models import CalendarEventRow, CalendarSync
from jess.db.calendar_write_models import CalendarWrite, JessCalendarRow
from jess.db.connection_models import CalendarRow, Connection, ConnectionRead
from jess.db.decision_models import Decision
from jess.db.event_models import Event
from jess.db.go_back_models import GoBack
from jess.db.item_models import BodyRevision, Item, ItemEvent, ItemLabel, ItemLink, Label, WaitingOn
from jess.db.onboarding_models import Onboarding, OnboardingMark
from jess.db.place_models import Place
from jess.db.planning_models import Measure, MeasureReading, PlannedBlock, WeekObjective
from jess.db.reminder_models import Condition, ConditionState, Reminder
from jess.db.scheduling_models import OpeningHours, RuleWindow, SchedulingRule, TimeRange, TravelRulesRow, Window
from jess.db.secret_models import SecretRow, SecretUse
from jess.db.series_models import Occurrence, Series
from jess.db.time_models import Routine, Run, Wake
from jess.db.update_models import UpdateOffer, UpdateResult

__all__ = [
    "NAMING_CONVENTION",
    "BackupCleanup",
    "Base",
    "BodyRevision",
    "CalendarEventRow",
    "CalendarRow",
    "CalendarSync",
    "CalendarWrite",
    "Change",
    "ChangeSet",
    "Condition",
    "ConditionState",
    "Connection",
    "ConnectionRead",
    "Decision",
    "Event",
    "GoBack",
    "IdempotencyKey",
    "Item",
    "ItemEvent",
    "ItemLabel",
    "ItemLink",
    "JessCalendarRow",
    "Label",
    "Measure",
    "MeasureReading",
    "Occurrence",
    "Onboarding",
    "OnboardingMark",
    "OpeningHours",
    "Passkey",
    "PasskeyChallenge",
    "Place",
    "PlannedBlock",
    "Reminder",
    "RestoreTest",
    "Routine",
    "RuleWindow",
    "Run",
    "SchedulingRule",
    "SecretRow",
    "SecretUse",
    "Series",
    "SetupCode",
    "Shortcut",
    "SignInSession",
    "Space",
    "TimeRange",
    "TravelRulesRow",
    "UpdateOffer",
    "UpdatePause",
    "UpdateResult",
    "User",
    "UserSettings",
    "WaitingOn",
    "Wake",
    "WeekObjective",
    "Window",
    "WorkerTick",
]


class WorkerTick(Base):
    """
    The last time each worker showed it was alive, written at a regular interval.

    A system table: it belongs to the instance, not to a user, so it has no `user_id`.
    """

    __tablename__ = "worker_ticks"

    worker: Mapped[str] = mapped_column(Text, primary_key=True)
    ticked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class UpdatePause(Base):
    """
    The update pause, one row: `none`, `draining` or `read_only` (`jess.db.pause`). Only the admin API changes it.

    A system table, without `user_id`.
    """

    __tablename__ = "update_pause"
    __table_args__ = (
        CheckConstraint("id", name="single_row"),
        CheckConstraint("state IN ('none', 'draining', 'read_only')", name="state"),
    )

    id: Mapped[bool] = mapped_column(Boolean, primary_key=True, server_default=true())
    state: Mapped[str] = mapped_column(Text)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class User(Base):
    """The instance's user. One instance has one: `only_one` is true and unique, so a second row is refused."""

    __tablename__ = "users"
    __table_args__ = (CheckConstraint("only_one", name="only_one"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    only_one: Mapped[bool] = mapped_column(Boolean, server_default=true(), unique=True)
    created_at: Mapped[datetime] = created_at_column()


class Space(Base):
    """A space separates accounts and rules (features §4). Its name is unique per user, ignoring case."""

    __tablename__ = "spaces"
    __table_args__ = (
        CheckConstraint("name = btrim(name) AND length(name) BETWEEN 1 AND 60", name="name"),
        Index("uq_spaces_user_id_lower_name", "user_id", text("lower(name)"), unique=True),
        CheckConstraint("paused OR paused_until IS NULL", name="paused"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    name: Mapped[str] = mapped_column(Text)
    # Its routines, conditions and follow-ups paused until that moment, or until resumed; your reminders still come
    paused: Mapped[bool] = mapped_column(Boolean, server_default=false())
    paused_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()


class UserSettings(Base):
    """The user's settings (tech §2.6), one row, written by the first change: without it, all have their defaults."""

    __tablename__ = "settings"
    __table_args__ = (
        CheckConstraint("name = btrim(name) AND length(name) BETWEEN 1 AND 100", name="name"),
        CheckConstraint("length(home_place) BETWEEN 1 AND 500", name="home_place"),
        CheckConstraint("length(home_time_zone) BETWEEN 1 AND 64", name="home_time_zone"),
        CheckConstraint("length(locale) BETWEEN 2 AND 35", name="locale"),
        CheckConstraint("length(time_zone) BETWEEN 1 AND 64", name="time_zone"),
        CheckConstraint("region_override ~ '^[A-Z]{2}$'", name="region_override"),
        CheckConstraint("update_mode IN ('auto', 'ask')", name="update_mode"),
        CheckConstraint("backup_limit_gb > 0", name="backup_limit_gb"),
        CheckConstraint("planning_weeks BETWEEN 1 AND 4", name="planning_weeks"),
    )

    user_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("users.id"), primary_key=True)
    name: Mapped[str | None] = mapped_column(Text)
    home_place: Mapped[str | None] = mapped_column(Text)
    home_time_zone: Mapped[str | None] = mapped_column(Text)
    # The browser's language and the device's time zone, as the app last reported them
    locale: Mapped[str | None] = mapped_column(Text)
    time_zone: Mapped[str | None] = mapped_column(Text)
    region_override: Mapped[str | None] = mapped_column(Text)
    theme_enabled: Mapped[bool] = mapped_column(Boolean)
    update_mode: Mapped[str] = mapped_column(Text)
    # Keys shown on buttons, on a computer
    keys_shown: Mapped[bool] = mapped_column(Boolean, server_default=true())
    backup_limit_gb: Mapped[int] = mapped_column(Integer, server_default=text("5"))
    # How many weeks a replan places blocks in, this one included
    planning_weeks: Mapped[int] = mapped_column(Integer, server_default=text("1"))


class Shortcut(Base):
    """A keyboard shortcut: action → key, each unique per user (tech §1.16)."""

    __tablename__ = "shortcuts"
    __table_args__ = (
        UniqueConstraint("user_id", "action"),
        UniqueConstraint("user_id", "key"),
        CheckConstraint("action ~ '^[a-z][a-z0-9_.-]{0,63}$'", name="action"),
        CheckConstraint("length(key) BETWEEN 1 AND 32", name="key"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    action: Mapped[str] = mapped_column(Text)
    key: Mapped[str] = mapped_column(Text)


class IdempotencyKey(Base):
    """A write's idempotency key, the hash of its request and its response, kept 30 days (tech §1.16)."""

    __tablename__ = "idempotency_keys"
    __table_args__ = (
        UniqueConstraint("user_id", "key"),
        CheckConstraint("length(key) BETWEEN 1 AND 255", name="key"),
        Index("ix_idempotency_keys_created_at", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    key: Mapped[str] = mapped_column(Text)
    request_hash: Mapped[bytes] = mapped_column(LargeBinary)
    status_code: Mapped[int] = mapped_column(Integer)
    content_type: Mapped[str | None] = mapped_column(Text)
    body: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = created_at_column()


class ChangeSet(Base):
    """
    One command's changes, or one failure, as Activity shows it (tech §2.1, §2.7).

    `space_id` is a plain tag: a removed space keeps its history. An undo names the change set it undid in `undoes`,
    unique, so a change set is undone at most once.
    """

    __tablename__ = "change_sets"
    __table_args__ = (
        CheckConstraint("actor IN ('you', 'jess', 'system')", name="actor"),
        CheckConstraint("length(summary) BETWEEN 1 AND 500", name="summary"),
        Index("ix_change_sets_user_id_id", "user_id", "id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    created_at: Mapped[datetime] = created_at_column()
    actor: Mapped[str] = mapped_column(Text)
    command: Mapped[str | None] = mapped_column(Text)
    summary: Mapped[str] = mapped_column(Text)
    space_id: Mapped[UUID | None] = mapped_column(Uuid)
    undoes: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("change_sets.id"), unique=True)
    failure: Mapped[str | None] = mapped_column(Text)


class Change(Base):
    """
    One row's values before and after a change set, written by the command layer's trigger.

    `before` is null for a row the change set added, `after` for one it removed; for a changed row, both hold only the
    columns that changed. The change set row is written after its changes, so the key is checked at commit.
    """

    __tablename__ = "changes"
    __table_args__ = (
        UniqueConstraint("change_set_id", "table_name", "row_id"),
        CheckConstraint("before IS NOT NULL OR after IS NOT NULL", name="values"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, server_default=func.uuidv7())
    change_set_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("change_sets.id", deferrable=True, initially="DEFERRED")
    )
    user_id: Mapped[UUID] = user_id_column()
    table_name: Mapped[str] = mapped_column(Text)
    row_id: Mapped[UUID] = mapped_column(Uuid)
    before: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    after: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
