"""What Jess did to where your emails are (tech §5.1): one row for each time it archived or labelled some, gone once undone."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import ARRAY, CheckConstraint, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

MOVE_CHECKS = {
    "emails": "cardinality(email_ids) BETWEEN 1 AND 100",
    "place": "num_nonnulls(added, removed) = 1",
}


class MailMove(Base):
    """Written by a command, with plain ids: the account may be removed since."""

    __tablename__ = "mail_moves"
    __table_args__ = tuple(CheckConstraint(check, name=name) for name, check in MOVE_CHECKS.items())

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # The effect's line in the journal
    effect_id: Mapped[UUID] = mapped_column(Uuid)
    connection_id: Mapped[UUID] = mapped_column(Uuid)
    # The provider's: only those it really moved
    email_ids: Mapped[list[str]] = mapped_column(ARRAY(Text))
    # The place they were put in, or taken out of: the inbox, or a label's id
    added: Mapped[str | None] = mapped_column(Text)
    removed: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_column()
