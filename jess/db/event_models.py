"""The event log the app's live stream reads (tech §1.16): one event per change set, written by the database."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import ARRAY, BigInteger, Index, Text, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column


class Event(Base):
    """
    Something changed for the user: the tables a change set wrote, empty for a failure or an entry of history.

    Written by the trigger on `change_sets` (`jess_record_event`), so a change made by the API and one made by the
    worker both arrive; the app account only reads it. `tx` is the writing transaction's id: events are read in the
    order (`tx`, `id`), and only once every transaction before them has ended, so none is skipped (`jess.events`).
    Kept a day.
    """

    __tablename__ = "events"
    __table_args__ = (Index("ix_events_tx_id", "tx", "id"), Index("ix_events_created_at", "created_at"))

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, server_default=func.uuidv7())
    user_id: Mapped[UUID] = user_id_column()
    tx: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = created_at_column()
    tables: Mapped[list[str]] = mapped_column(ARRAY(Text))
