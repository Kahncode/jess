"""
`mail_follows`: the threads where an answer of someone else is waited for (features §13, D143), and how far each is.

It follows the mail, your labels and what your tasks wait on, so no command writes it. Whether one still waits is worked
out from those each time (`jess.commands.mail_follow_ups.standing`): only what nothing else says is kept here.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Text, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

FOLLOW_CHECKS = {
    "thread": "length(thread_id) BETWEEN 1 AND 255",
    "address": "length(address) BETWEEN 1 AND 320",
    "label": "label IN ('manage', 'follow') AND (label IS NULL) = (labelled_at IS NULL)",
    # With no thread yet, it is a task that waits on someone by their address
    "whom": "thread_id IS NOT NULL OR (address IS NOT NULL AND wait_id IS NOT NULL)",
}


class MailFollow(Base):
    __tablename__ = "mail_follows"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in FOLLOW_CHECKS.items()),
        UniqueConstraint("connection_id", "thread_id"),
        UniqueConstraint("wait_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    connection_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("connections.id", ondelete="CASCADE"))
    thread_id: Mapped[str | None] = mapped_column(Text)
    # Whoever a task waits on, when it is known by the address alone
    address: Mapped[str | None] = mapped_column(Text)
    # Yours on the thread, and since when
    label: Mapped[str | None] = mapped_column(Text)
    labelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Of `waiting_on`: a plain reference, as an undo may take it away
    wait_id: Mapped[UUID | None] = mapped_column(Uuid)
    # The wait that was chased, by when it began: it isn't again, unless you said to wait
    settled_for: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # You said to wait: not before then
    snoozed_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # When a follow-up last left
    chased_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The run that writes the follow-up, and the draft it wrote, until what becomes of it is known
    run_id: Mapped[UUID | None] = mapped_column(Uuid, index=True)
    draft_id: Mapped[UUID | None] = mapped_column(Uuid)
    created_at: Mapped[datetime] = created_at_column()
