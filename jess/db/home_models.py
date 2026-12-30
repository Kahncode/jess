"""Going out from home (tech §5.5): whether you turned it on, by which computer, and what its test found."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base

# Turned on, it says all that its test found
WHOLE = "turned_on_at IS NULL OR num_nulls(computer_address, computer_name, home_address, server_address) = 0"


class HomeRoute(Base):
    """
    One row for you, once it was turned on or suggested.

    The commands don't record it: only its test may turn it on, never an undo.
    """

    __tablename__ = "home_routes"
    __table_args__ = (CheckConstraint(WHOLE, name="whole"),)

    user_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("users.id"), primary_key=True)
    # None: everything goes out from the server
    turned_on_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The computer, in your tailnet
    computer_address: Mapped[str | None] = mapped_column(Text)
    computer_name: Mapped[str | None] = mapped_column(Text)
    # As sites saw them, in the test that turned it on
    home_address: Mapped[str | None] = mapped_column(Text)
    server_address: Mapped[str | None] = mapped_column(Text)
    # A page or a search was answered through it
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The card that proposes it was raised, or is no longer needed: it never comes again
    suggested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
