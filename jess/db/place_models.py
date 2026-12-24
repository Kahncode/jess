"""
The places your items happen at (features §3; tech §2.2): only those you picked or typed.

Nothing else that a search of your contacts or of Google found is ever stored.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, Double, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

PLACE_CHECKS = {
    "source": "source IN ('typed', 'home', 'contact', 'google')",
    "text": "address = btrim(address) AND length(address) BETWEEN 1 AND 1000 AND length(name) BETWEEN 1 AND 500",
    # What a contact or Google calls it, and its id there: an address you typed has neither
    "found": (
        "(source IN ('contact', 'google')) = (name IS NOT NULL)"
        " AND (name IS NULL) = (source_ref IS NULL) AND length(source_ref) BETWEEN 1 AND 1024"
    ),
    # Someone else's words (tech §1.3)
    "untrusted": "untrusted = (source IN ('contact', 'google'))",
    "position": (
        "(latitude IS NULL) = (longitude IS NULL) AND latitude BETWEEN -90 AND 90 AND longitude BETWEEN -180 AND 180"
    ),
}


class Place(Base):
    """A place of one item or of several: `items.place_id` names it. Home's address follows your settings."""

    __tablename__ = "places"
    __table_args__ = tuple(CheckConstraint(check, name=name) for name, check in PLACE_CHECKS.items())

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    source: Mapped[str] = mapped_column(Text)
    name: Mapped[str | None] = mapped_column(Text)
    address: Mapped[str] = mapped_column(Text)
    # When Google Maps gave it
    latitude: Mapped[float | None] = mapped_column(Double)
    longitude: Mapped[float | None] = mapped_column(Double)
    source_ref: Mapped[str | None] = mapped_column(Text)
    untrusted: Mapped[bool]
    created_at: Mapped[datetime] = created_at_column()
