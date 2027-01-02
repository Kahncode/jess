"""
Where a day starts and ends, and how you get around there (features §7b): home, or where you stay on a trip.

On a trip, public transport and walking: your bike is at home, unless you said there is one. The way to what you leave
by is the trip's too, from home: a bike left at the airport isn't there when you come back elsewhere, or at night.
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.settings import read_settings
from jess.db.trip_models import Trip, TripEvent


@dataclass(frozen=True)
class Stay:
    """`address` None: you didn't say where you stay, so no way from there is known."""

    address: str | None
    bike: bool
    # You are at home still, and leave from there
    at_home: bool = False


@dataclass(frozen=True)
class OnTrip:
    starts_at: datetime
    ends_at: datetime | None
    stay: Stay


@dataclass(frozen=True)
class Leg:
    """A flight or a train of a trip. `stay` None: the next of several, which you are at already."""

    stay: Stay | None


@dataclass(frozen=True)
class Stays:
    """Every trip's, and what the events of each are of it."""

    trips: tuple[OnTrip, ...]
    # By the event's row: the ways there and back, and None for where you stay
    events: dict[UUID, Leg | None]

    @classmethod
    async def read(cls, session: AsyncSession) -> Stays:
        home = (await read_settings(session)).home_place
        rows = (await session.execute(select(Trip).order_by(Trip.starts_at, Trip.id))).scalars().all()
        of = {row.id: Stay(row.base_address, row.bike) for row in rows}
        events, seen = dict[UUID, Leg | None](), set[tuple[UUID, str]]()
        query = select(TripEvent).order_by(TripEvent.starts_at, TripEvent.id)
        for event in (await session.execute(query)).scalars():
            stay = of[event.trip_id]
            if event.part == "stays":
                events[event.event_id] = None
                continue
            leaves = stay if event.part == "returns" else Stay(home, stay.bike, at_home=True)
            events[event.event_id] = Leg(None if (event.trip_id, event.part) in seen else leaves)
            seen.add((event.trip_id, event.part))
        return cls(tuple(OnTrip(row.starts_at, row.ends_at, of[row.id]) for row in rows), events)

    def during(self, starts_at: datetime, ends_at: datetime) -> tuple[OnTrip, ...]:
        return tuple(
            each
            for each in self.trips
            if each.starts_at < ends_at and (each.ends_at is None or starts_at < each.ends_at)
        )

    def at(self, moment: datetime) -> Stay | None:
        """Where you stay then. None: you are at home. When two trips are on, it is the one that began last."""
        on = [
            each for each in self.trips if each.starts_at <= moment and (each.ends_at is None or moment < each.ends_at)
        ]
        return on[-1].stay if on else None
