"""
Your connected accounts (tech §5.1) and their calendars. Never a token: `secrets` holds those (tech §6.1).

- `connections`: one row per account, written by commands. Its secrets are the inventory's of the connection named
  after its provider and id (`shared.sign_in_contract.connection_name`).
- `calendars`: every calendar of each account, as last read, written by commands.
- `connection_reads`: when each account was last read, when it is next, and what stopped the last read. The reads' own:
  they come every minute or two, and Activity shows what they changed, not that they ran.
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
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

_PROBLEMS = (
    "('not_signed_in', 'sign_in_ended', 'client_refused', 'permission_missing', 'api_switched_off',"
    " 'refused_by_organization')"
)
READ_PROBLEMS = f"problem IN {_PROBLEMS[:-1]}, 'rate_limited', 'unreachable', 'calendar_closed')"
_PERMISSIONS = (
    "ARRAY['calendars_list', 'events_read', 'jess_calendar', 'own_events_write', 'contacts_read',"
    " 'mail_read', 'mail_labels', 'mail_drafts', 'mail_send', 'mail_organize',"
    " 'mail_auto_reply',"
    " 'drive_files', 'drive_meet', 'drive_read', 'drive_write']"
)
CONNECTION_CHECKS = {
    "provider": "provider IN ('google')",
    "kind": "kind IN ('personal', 'work')",
    "name": "length(name) BETWEEN 1 AND 320",
    "account": "length(account_id) BETWEEN 1 AND 255 AND (account_id IS NULL) = (project IS NULL)",
    "granted": f"granted <@ {_PERMISSIONS}",
    "mail": "mail OR NOT (mail_send OR mail_organize OR mail_auto_reply)",
    "drive": (
        "drive_sees IN ('made', 'meet', 'folders', 'all') AND (NOT drive_write OR drive_sees IN ('folders', 'all'))"
    ),
    "drive_folders": "cardinality(drive_folders) <= 50 AND array_position(drive_folders, NULL) IS NULL",
    "people_back": "people_back IS NULL OR (mail AND people_back IN ('none', 'three_months', 'year', 'everything'))",
    "health": "health IN ('working', 'broken') AND (health = 'broken') = (problem IS NOT NULL)",
    "problem": f"problem IN {_PROBLEMS}",
    "broken_since": "broken_since IS NULL OR health = 'broken'",
    "client_id": "length(client_id) BETWEEN 1 AND 255",
}
CALENDAR_CHECKS = {
    "text": "length(external_id) BETWEEN 1 AND 1024 AND length(name) BETWEEN 1 AND 200",
    "color": "color ~ '^#[0-9a-f]{6}$'",
    "role": "role IN ('owner', 'writer', 'reader', 'free_busy')",
}

READ_CHECKS = {
    "failures": "failures >= 0",
    "changed": "changed >= 0",
    "problem": READ_PROBLEMS,
}


class Connection(Base):
    __tablename__ = "connections"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in CONNECTION_CHECKS.items()),
        # An account is connected once
        UniqueConstraint("user_id", "provider", "account_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    provider: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    space_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("spaces.id"), index=True)
    # The provider's stable id of the account, None until the first sign-in. It never changes after
    account_id: Mapped[str | None] = mapped_column(Text)
    # Its address, once it was read; until then what it is, "Google, work account"
    name: Mapped[str] = mapped_column(Text)
    # What you allowed at the last sign-in, in Jess's terms (`Permission`)
    granted: Mapped[list[str]] = mapped_column(ARRAY(Text))
    # What Jess may do in its mailbox (`MailChoice`): what you chose, whatever the last sign-in allowed
    mail: Mapped[bool] = mapped_column(Boolean, server_default="false")
    mail_send: Mapped[bool] = mapped_column(Boolean, server_default="false")
    mail_organize: Mapped[bool] = mapped_column(Boolean, server_default="false")
    mail_auto_reply: Mapped[bool] = mapped_column(Boolean, server_default="false")
    # What it sees in Drive (`DriveChoice`), chosen in the same way: `secrets` keeps to it. The folders by the provider's ids
    drive_sees: Mapped[str] = mapped_column(Text, server_default="made")
    drive_write: Mapped[bool] = mapped_column(Boolean, server_default="false")
    drive_folders: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    # How far back to look for the people you wrote to (`Back`), None until you said
    people_back: Mapped[str | None] = mapped_column(Text)
    # The number of the provider's project its app belongs to
    project: Mapped[str | None] = mapped_column(Text)
    # The app of the last sign-in started, None before one. Its secret is in the vault alone
    client_id: Mapped[str | None] = mapped_column(Text)
    health: Mapped[str] = mapped_column(Text)
    problem: Mapped[str | None] = mapped_column(Text)
    # Since when an account that was read before can't be: what its card in the Inbox is about
    broken_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_column()


class CalendarRow(Base):
    __tablename__ = "calendars"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in CALENDAR_CHECKS.items()),
        UniqueConstraint("connection_id", "external_id"),
        Index("uq_calendars_connection_id_main", "connection_id", unique=True, postgresql_where=text("main")),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    connection_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("connections.id"))
    external_id: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(Text)
    color: Mapped[str | None] = mapped_column(Text)
    role: Mapped[str] = mapped_column(Text)
    main: Mapped[bool] = mapped_column(Boolean)
    created_at: Mapped[datetime] = created_at_column()


class ConnectionRead(Base):
    __tablename__ = "connection_reads"
    __table_args__ = tuple(CheckConstraint(check, name=name) for name, check in READ_CHECKS.items())

    connection_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("connections.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[UUID] = user_id_column()
    # Its list of calendars. None: never yet
    last_read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # Reads of the whole account that failed in a row: each waits longer for the next
    failures: Mapped[int] = mapped_column(Integer)
    problem: Mapped[str | None] = mapped_column(Text)
    # The provider asked not to be called before
    wait_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # How many events its syncs found changed since the last sign-in: what you missed meanwhile
    changed: Mapped[int] = mapped_column(Integer, server_default="0")
