"""A trip changed by its days (features §7b), as you give them: on home's clock, each keeping the time it had."""

from datetime import date, datetime, timedelta
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.trips.commands import ChangeTrip, get_trip
from jess.commands.zones import home_zone

_DAY = timedelta(days=1)


async def change_trip(
    session: AsyncSession,
    trip_id: UUID,
    *,
    first_day: date | None = None,
    last_day: date | None = None,
    **given: Any,  # noqa: ANN401 - what `ChangeTrip` takes, which checks it
) -> ChangeTrip:
    """The command that does it. What is given as none that a trip can't be without stays as it is, but its address."""
    trip = await get_trip(session, trip_id)
    changes: dict[str, Any] = {
        name: value for name, value in given.items() if value is not None or name == "base_address"
    }
    if first_day is not None or last_day is not None:
        home = await home_zone(session)
        if first_day is not None:
            changes["starts_at"] = _on(first_day, trip.starts_at.astimezone(home), home)
        if last_day is not None:
            changes["ends_at"] = _until(last_day, trip.ends_at, home)
    return ChangeTrip.model_validate(changes | {"trip_id": trip.id})


def _on(day: date, was: datetime, home: ZoneInfo) -> datetime:
    return datetime.combine(day, was.time(), home)


def _until(day: date, was: datetime | None, home: ZoneInfo) -> datetime:
    """A whole day ends at the midnight after it, as does one of a trip that had no end."""
    local = None if was is None else was.astimezone(home)
    if local is None or local.time() == datetime.min.time():
        return datetime.combine(day + _DAY, datetime.min.time(), home)
    return _on(day, local, home)
