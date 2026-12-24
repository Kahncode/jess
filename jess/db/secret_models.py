"""
The secret inventory (tech §6.1): what each secret of the vault is, and its uses. Never a value.

- `secrets`: one row per secret, written from what the `secrets` container says happened (`jess.commands.secrets`), so
  the inventory follows the vault. No undo can bring a deleted key back, so the command layer doesn't record its rows:
  Activity has an entry for each change, with nothing to undo.
- `secret_uses`: history, one row for each request sent with a secret in a run. Its id is its entry's in Activity. A use
  outside a run, such as the calendars' reads, only moves its secret's `last_used_at` (D82).
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Text, Uuid
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, user_id_column

KINDS = "('oauth_token', 'api_key', 'website_login', 'card', 'bot_token', 'bucket_key', 'oauth_client', 'maps_key')"
SECRET_CHECKS = {
    "kind": f"kind IN {KINDS}",
    "text": "length(name) BETWEEN 1 AND 80 AND length(purpose) <= 200 AND length(get_again) <= 500",
    "back": "back_at IS NULL OR missing_since IS NOT NULL",
}


class SecretRow(Base):
    """A secret of the vault, under the id it has there."""

    __tablename__ = "secrets"
    __table_args__ = tuple(CheckConstraint(check, name=name) for name, check in SECRET_CHECKS.items())

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    name: Mapped[str] = mapped_column(Text)
    # What it is for, in plain words
    purpose: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(Text)
    # Who may use it: a connection or, when `standalone`, the part of Jess that does
    connection: Mapped[str] = mapped_column(Text)
    standalone: Mapped[bool] = mapped_column(Boolean)
    space_id: Mapped[UUID | None] = mapped_column(Uuid, ForeignKey("spaces.id", ondelete="SET NULL"))
    scopes: Mapped[list[str]] = mapped_column(ARRAY(Text))
    # The only places it may be sent. The vault keeps its own copy, which is the one the broker checks
    allowed_hosts: Mapped[list[str]] = mapped_column(ARRAY(Text))
    # How to get it again
    get_again: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # When its value was last saved: added, then replaced
    saved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The reconnect checklist (`jess.commands.secrets.reconnect`): since when the vault no longer holds it, and when its
    # new value passed a test call. The first alone: what needs it waits
    missing_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    back_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SecretUse(Base):
    __tablename__ = "secret_uses"
    __table_args__ = (Index("ix_secret_uses_secret_id_used_at", "secret_id", "used_at"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # A plain id, as is its run's: a deleted secret keeps its history
    secret_id: Mapped[UUID] = mapped_column(Uuid)
    connection: Mapped[str] = mapped_column(Text)
    run_id: Mapped[UUID] = mapped_column(Uuid)
    host: Mapped[str] = mapped_column(Text)
    used_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
