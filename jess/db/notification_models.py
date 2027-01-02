"""
What may interrupt you (tech §3.12): every candidate with what became of it, and what you said "Less of this" to.

- `notifications`: written by `jess.commands.notifications` alone. History, like Activity.
- `less_of_this`: written by commands, with undo.
- `app_notices`: what a device with the app in front shows there instead of a push. Gone with the device.
"""

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, Text, UniqueConstraint, Uuid, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column


class NotificationKind(StrEnum):
    """The only five reasons to interrupt you (features §22). Stored: never rename one."""

    # A decision whose time would pass before your next check-in
    DECISION = "decision"
    # A failure of something you depend on
    FAILURE = "failure"
    # What you asked to be told about, at a time or when it happens
    ASKED = "asked"
    CHECK_IN = "check_in"
    # The time of a task you do together with Jess came
    TOGETHER = "together"


class NotificationState(StrEnum):
    HELD = "held"
    SENT = "sent"
    # Never sent: it waits in the Inbox, for your next check-in
    REFUSED = "refused"
    # What it was about was over before it could go out
    SETTLED = "settled"


class NotificationReason(StrEnum):
    """Why it was sent, held or refused. Stored: never rename one."""

    # Sent, one for each kind
    BEFORE_CHECK_IN = "before_check_in"
    FAILED = "failed"
    ASKED = "asked"
    CHECK_IN = "check_in"
    TOGETHER = "together"
    # Held
    GATHERING = "gathering"
    TIME_OFF = "time_off"
    QUIET_HOURS = "quiet_hours"
    NEXT_CHECK_IN = "next_check_in"
    # Refused
    KIND_OFF = "kind_off"
    LESS_OF_THIS = "less_of_this"
    DAILY_LIMIT = "daily_limit"
    TOLD_AT_CHECK_IN = "told_at_check_in"
    NO_DEVICE = "no_device"
    # Settled
    SETTLED = "settled"


def _one_of(values: type[StrEnum]) -> str:
    return ", ".join(f"'{each.value}'" for each in values)


KINDS, STATES, REASONS = _one_of(NotificationKind), _one_of(NotificationState), _one_of(NotificationReason)


class NotificationRow(Base):
    """
    A candidate, once for its matter in a state: raised with the same `material`, it is this one again.

    A failure's `material` is its incident, so all that fails in one is one candidate.
    """

    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(f"kind IN ({KINDS})", name="kind"),
        CheckConstraint(f"state IN ({STATES})", name="state"),
        CheckConstraint(f"reason IN ({REASONS})", name="reason"),
        CheckConstraint("(state = 'held') = (look_at IS NOT NULL)", name="held"),
        CheckConstraint("(state = 'sent') = (sent_at IS NOT NULL)", name="sent"),
        UniqueConstraint("user_id", "matter", "material"),
        Index("ix_notifications_look_at", "look_at", postgresql_where=text("state = 'held'")),
        Index("ix_notifications_decision_id", "decision_id"),
        Index("ix_notifications_change_set_id", "change_set_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    kind: Mapped[str] = mapped_column(Text)
    matter: Mapped[str] = mapped_column(Text)
    material: Mapped[str] = mapped_column(Text)
    # What "Less of this" covers: a kind of card, a routine or a connection. None: it isn't offered
    sort: Mapped[str | None] = mapped_column(Text)
    # Its card, while there is one: a check-in has none
    decision_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("decisions.id", ondelete="SET NULL"))
    title: Mapped[str] = mapped_column(Text)
    line: Mapped[str] = mapped_column(Text)
    # The page of the app it opens
    opens: Mapped[str] = mapped_column(Text)
    decide_by: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    state: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    # The reason in words, with its times, for Activity
    why: Mapped[str] = mapped_column(Text)
    # When it last became a candidate: as it was raised, or reopened by Undo
    since: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # While held: when it is looked at again
    look_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The devices it went to, by their session, and those that showed it in the app
    devices: Mapped[list[UUID]] = mapped_column(ARRAY(Uuid), server_default=text("'{}'"))
    shown_on: Mapped[list[UUID]] = mapped_column(ARRAY(Uuid), server_default=text("'{}'"))
    # Its entry in Activity: those that went out as one have the same
    change_set_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("change_sets.id"))
    created_at: Mapped[datetime] = created_at_column()


class LessOfThis(Base):
    """What waits for your next check-in from now on (D154)."""

    __tablename__ = "less_of_this"
    __table_args__ = (UniqueConstraint("user_id", "sort"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    sort: Mapped[str] = mapped_column(Text)
    # The routine or the account it is, or the card you said it on
    name: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()


class AppNotice(Base):
    """A notification for a device with the app in front: its stream shows it there (`jess.api.events`)."""

    __tablename__ = "app_notices"
    __table_args__ = (Index("ix_app_notices_session_id_tx", "session_id", "tx"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    session_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("sessions.id", ondelete="CASCADE"))
    # The transaction that wrote it, as its event in the log has it
    tx: Mapped[int] = mapped_column(BigInteger, server_default=text("pg_current_xact_id()::text::bigint"))
    title: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)
    opens: Mapped[str] = mapped_column(Text)
    # The notifications "Less of this" on it is said of
    less: Mapped[list[UUID]] = mapped_column(ARRAY(Uuid), server_default=text("'{}'"))
    created_at: Mapped[datetime] = created_at_column()
