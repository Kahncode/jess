"""
The tables, as SQLAlchemy models. The migrations create them; a test checks the two agree.

Change sets are in `jess.db.change_models`, what you add in `jess.db.capture_models`, the files among it in `jess.db.source_models`, items and their side tables in `jess.db.item_models`, decision cards in
`jess.db.decision_models`, the onboarding's progress in `jess.db.onboarding_models`, planning's in `jess.db.planning_models` and `jess.db.passed_models`,
your windows and scheduling rules in `jess.db.scheduling_models`, models and what they cost in `jess.db.model_models`, the
soul file in `jess.db.agreement_models`, repeating series in `jess.db.series_models`, conditions and reminders in
`jess.db.reminder_models`, rituals in `jess.db.ritual_models`, runs in `jess.db.time_models`, what each did in `jess.db.run_models`, updates in
`jess.db.update_models`, going back in `jess.db.go_back_models`, the secret inventory in `jess.db.secret_models`, connected accounts in
`jess.db.connection_models`, what Jess keeps of your mail in `jess.db.mail_models`, what Jess writes in their calendars in `jess.db.calendar_write_models`,
what Jess does outside and what you allow in `jess.db.effect_models`, what it learns from in `jess.db.learning_models`,
the texts checked for orders in `jess.db.injection_models`, the people and companies around you in `jess.db.people_models`,
how you write in `jess.db.writing_models`.
Every table of user data has a `user_id`, under row-level security (`jess.db.user`). The command layer's trigger records
those commands write (`jess.commands`); the rest are in `jess.db.user.BOOKKEEPING_TABLES`.
"""

from datetime import datetime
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
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from jess.db import (  # noqa: F401 - so `Base.metadata` holds every table
    agreement_models,
    contact_models,
    injection_models,
    mail_follow_models,
    mail_meeting_models,
    mail_models,
    mail_move_models,
    mail_sorting_models,
    meeting_note_models,
    model_models,
    offered_time_models,
    passed_models,
    push_models,
    writing_models,
)
from jess.db.access_tables import Passkey, PasskeyChallenge, SetupCode, SignInSession
from jess.db.backup_models import BackupCleanup, RestoreTest
from jess.db.base import NAMING_CONVENTION, Base, created_at_column, user_id_column
from jess.db.brain_models import BrainPage
from jess.db.calendar_models import CalendarEventRow, CalendarSync
from jess.db.calendar_write_models import CalendarWrite, EventChangeRow, JessCalendarRow
from jess.db.capture_models import Capture, CaptureThing
from jess.db.change_models import Change, ChangeSet
from jess.db.connection_models import CalendarRow, Connection, ConnectionRead
from jess.db.decision_models import Decision
from jess.db.effect_models import ApprovalGrant, Decline, EffectRow, TrustRuleRow
from jess.db.event_models import Event
from jess.db.go_back_models import GoBack
from jess.db.item_models import BodyRevision, Item, ItemEvent, ItemLabel, ItemLink, Label, WaitingOn
from jess.db.learning_models import ItemArea, ProposalAnswer
from jess.db.onboarding_models import Onboarding, OnboardingMark
from jess.db.people_models import ContactAddress, ItemPerson, Organisation, Person
from jess.db.place_models import Place
from jess.db.planning_models import Measure, MeasureReading, PlannedBlock, WeekObjective
from jess.db.reminder_models import Condition, ConditionState, Reminder
from jess.db.ritual_models import Ritual, RitualPart, RitualRun, RitualRunPart
from jess.db.run_models import RunEvent, RunReached, RunSource, ToolCall
from jess.db.scheduling_models import OpeningHours, RuleWindow, SchedulingRule, TimeRange, TravelRulesRow, Window
from jess.db.secret_models import SecretRow, SecretUse
from jess.db.series_models import Occurrence, Series
from jess.db.source_models import SourceLink, SourceRow, SourceSegment
from jess.db.time_models import Routine, Run, Wake
from jess.db.update_models import UpdateOffer, UpdateResult

__all__ = [
    "NAMING_CONVENTION",
    "ApprovalGrant",
    "BackupCleanup",
    "Base",
    "BodyRevision",
    "BrainPage",
    "CalendarEventRow",
    "CalendarRow",
    "CalendarSync",
    "CalendarWrite",
    "Capture",
    "CaptureThing",
    "Change",
    "ChangeSet",
    "Condition",
    "ConditionState",
    "Connection",
    "ConnectionRead",
    "ContactAddress",
    "Decision",
    "Decline",
    "EffectRow",
    "Event",
    "EventChangeRow",
    "GoBack",
    "IdempotencyKey",
    "Item",
    "ItemArea",
    "ItemEvent",
    "ItemLabel",
    "ItemLink",
    "ItemPerson",
    "JessCalendarRow",
    "Label",
    "Measure",
    "MeasureReading",
    "Occurrence",
    "Onboarding",
    "OnboardingMark",
    "OpeningHours",
    "Organisation",
    "Passkey",
    "PasskeyChallenge",
    "Person",
    "Place",
    "PlannedBlock",
    "ProposalAnswer",
    "Reminder",
    "RestoreTest",
    "Ritual",
    "RitualPart",
    "RitualRun",
    "RitualRunPart",
    "Routine",
    "RuleWindow",
    "Run",
    "RunEvent",
    "RunReached",
    "RunSource",
    "SchedulingRule",
    "SecretRow",
    "SecretUse",
    "Series",
    "SetupCode",
    "Shortcut",
    "SignInSession",
    "SourceLink",
    "SourceRow",
    "SourceSegment",
    "Space",
    "TimeRange",
    "ToolCall",
    "TravelRulesRow",
    "TrustRuleRow",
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
