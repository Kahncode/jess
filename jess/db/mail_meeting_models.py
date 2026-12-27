"""
`mail_meetings`: the threads where a time to meet is discussed (features §14), and what was settled in each.

It follows the mail, so no command writes it: your answer to a question stays on its card. An email's text is never kept: the title and
the place are what a model took from it, so they are someone else's words.
"""

from datetime import date, datetime, time
from typing import Literal
from uuid import UUID

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Integer, Text, Time, UniqueConstraint, Uuid
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, user_id_column

MEETING_CHECKS = {
    "state": "state IN ('proposed', 'to_read', 'settled', 'asking', 'asked', 'there', 'left', 'unread')",
    "thread": "length(thread_id) BETWEEN 1 AND 255",
    "title": "length(title) <= 200 AND length(place) <= 200",
    "minutes": "minutes BETWEEN 5 AND 1440",
    "unclear": "unclear <@ ARRAY['day', 'time', 'length', 'place']",
    "times": "(starts_at IS NULL) = (ends_at IS NULL) AND ends_at > starts_at",
    "length_from": "length_from IN ('said', 'usual', 'default')",
}


class MailMeeting(Base):
    __tablename__ = "mail_meetings"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in MEETING_CHECKS.items()),
        UniqueConstraint("connection_id", "thread_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    connection_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("connections.id", ondelete="CASCADE"))
    thread_id: Mapped[str] = mapped_column(Text)
    # `proposed`: a time is discussed: your next answer may settle it. `to_read`: an email settles it. `settled`: to be
    # asked about. `asking`: a question waits. `asked`: its card was raised. `there`: an event is for it. `left`: nothing
    # is to be asked. `unread`: it seemed to give orders, or no model gave a valid answer
    state: Mapped[str] = mapped_column(Text)
    # The date of the last email looked at
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    title: Mapped[str] = mapped_column(Text, server_default="")
    place: Mapped[str] = mapped_column(Text, server_default="")
    day: Mapped[date | None] = mapped_column(Date)
    # On the clocks of `zone`, or on yours when the emails name none
    at_time: Mapped[time | None] = mapped_column(Time)
    zone: Mapped[str | None] = mapped_column(Text)
    # None: as long as your meetings with them usually are
    minutes: Mapped[int | None] = mapped_column(Integer)
    unclear: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    # The addresses of the others in its last email
    people: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    names: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default="{}")
    # What was asked: the times of the card
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Where their length comes from: `said` by the emails or by you, `usual` with them, or the `default`, an hour
    length_from: Mapped[Literal["said", "usual", "default"]] = mapped_column(Text, server_default="said")
    # The card or the question
    decision_id: Mapped[UUID | None] = mapped_column(Uuid)
