"""
Trips (features §7b, tech §3.10): where you are when it isn't home, and in which time zone.

- `trips`: one row for each trip you said yes to, or asked for. What follows you is in its time zone while it lasts
  (`jess.commands.zones`), unless you keep home's time.
- `trip_events`: the flights, trains and stays of a trip, as they were when it last followed them.
- `trip_looks`: the travel events read for trips, gone with them. The engine's own, so no command writes it.
"""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Text, UniqueConstraint, Uuid, false
from sqlalchemy.orm import Mapped, mapped_column

from jess.db.base import Base, created_at_column, user_id_column

TRIP_CHECKS = {
    "place": "place = btrim(place) AND length(place) BETWEEN 1 AND 80",
    "time_zone": "length(time_zone) BETWEEN 1 AND 64",
    "order": "ends_at > starts_at",
    "base_address": "length(base_address) BETWEEN 1 AND 500",
}
EVENT_CHECKS = {"part": "part IN ('goes', 'stays', 'returns')", "order": "ends_at >= starts_at"}
LOOK_CHECKS = {"digest": "digest ~ '^[0-9a-f]{64}$'"}


class Trip(Base):
    __tablename__ = "trips"
    __table_args__ = tuple(CheckConstraint(check, name=name) for name, check in TRIP_CHECKS.items())

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    place: Mapped[str] = mapped_column(Text)
    time_zone: Mapped[str] = mapped_column(Text)
    # You keep home's time there: nothing that follows you moves
    home_time: Mapped[bool] = mapped_column(Boolean, server_default=false())
    # From when you set off to when you are back
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    # None: until your device is back in home's time zone
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Where you stay
    base_address: Mapped[str | None] = mapped_column(Text)
    project_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("items.id"), index=True)
    # Its place and its address may be someone else's words (tech §1.3)
    untrusted: Mapped[bool] = mapped_column(Boolean, server_default=false())
    created_at: Mapped[datetime] = created_at_column()


class TripEvent(Base):
    __tablename__ = "trip_events"
    __table_args__ = (
        *(CheckConstraint(check, name=name) for name, check in EVENT_CHECKS.items()),
        UniqueConstraint("event_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    trip_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("trips.id"), index=True)
    # No keys: the copy of the calendars comes and goes, and the trip stays
    calendar_id: Mapped[UUID] = mapped_column(Uuid)
    event_id: Mapped[UUID] = mapped_column(Uuid)
    part: Mapped[str] = mapped_column(Text)
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class TripLook(Base):
    __tablename__ = "trip_looks"
    __table_args__ = tuple(CheckConstraint(check, name=name) for name, check in LOOK_CHECKS.items())

    event_id: Mapped[UUID] = mapped_column(Uuid, ForeignKey("calendar_events.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[UUID] = user_id_column()
    # Of the event, as it was read
    digest: Mapped[str] = mapped_column(Text)
    looked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
