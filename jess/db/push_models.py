"""
Where your notifications go (tech §3.12): the devices that take them, and what waits to reach one.

Both follow the device's sign-in session: they are gone with it, whatever ended it, so a device signed out gets nothing
more. No undo can bring a subscription back, so the command layer doesn't record these rows: Activity has an entry.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, Text, UniqueConstraint, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column


class PushSubscription(Base):
    """A device's address at its browser's push service, and the keys its notifications are encrypted with."""

    __tablename__ = "push_subscriptions"
    __table_args__ = (UniqueConstraint("user_id", "endpoint"),)

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # One for each device
    session_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("sessions.id", ondelete="CASCADE"), unique=True)
    endpoint: Mapped[str] = mapped_column(Text)
    p256dh: Mapped[str] = mapped_column(Text)
    auth: Mapped[str] = mapped_column(Text)
    # The public half of the key it subscribed with: it takes notifications signed with that one alone
    key: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()


class PushMessage(Base):
    """
    A notification on its way to one device. It goes once it is sent, given up or out of date.

    It is here rather than in its job's arguments, which the queue keeps and logs.
    """

    __tablename__ = "push_messages"
    __table_args__ = (
        CheckConstraint("tries >= 0", name="tries"),
        Index("ix_push_messages_subscription_id", "subscription_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    subscription_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("push_subscriptions.id", ondelete="CASCADE"))
    payload: Mapped[str] = mapped_column(Text)
    # When it no longer matters: never sent after
    until: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    tries: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    created_at: Mapped[datetime] = created_at_column()
