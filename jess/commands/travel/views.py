"""The trips of a period, as screens show them: when and how you go, or why there is no time for it."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import and_, or_, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.travel.between import Way
from jess.commands.travel.choosing import ModeReason
from jess.commands.travel.rules import TravelMode
from jess.commands.travel.times import NO_TRIP, WhyUnknown
from jess.db.calendar_models import CalendarEventRow
from jess.db.connection_models import CalendarRow
from jess.db.planning_models import TravelBlock
from jess.providers.events import Period


class TripView(BaseModel):
    id: UUID
    way: Way
    # What it is for: an event of `/api/calendar/events`, or a planned block. Both None once the event is gone
    event_id: UUID | None
    block_id: UUID | None
    # When you must be there, or may leave
    at: datetime
    # Addresses, None for home when it isn't set. They may be someone else's words
    origin: str | None
    destination: str | None
    # Of a place from Google Maps, whose words above are yours: `/api/places/{id}/now` says what it is called
    origin_place_id: UUID | None
    destination_place_id: UUID | None
    mode: TravelMode | None
    # None for a mode you asked for
    reason: ModeReason | None
    instead_of: TravelMode | None
    asked_mode: TravelMode | None
    starts_at: datetime | None
    ends_at: datetime | None
    # Why it has no time
    why: WhyUnknown | None
    # False: you can't be there when it begins
    in_time: bool
    # You moved or deleted it in Google, so it stays as you left it
    yours: bool


async def read_trips(session: AsyncSession, period: Period) -> list[TripView]:
    """Those that touch the period, and those that would but have no time. Not where none is needed."""
    row, event = TravelBlock, CalendarEventRow
    at = row.at.between(period.starts_at, period.ends_at)
    query = (
        select(row, event.id.label("event"))
        .outerjoin(CalendarRow, CalendarRow.external_id == row.calendar_id)
        .outerjoin(event, and_(event.calendar_id == CalendarRow.id, event.external_id == row.event_id))
        .where(or_(and_(row.starts_at < period.ends_at, row.ends_at > period.starts_at), row.starts_at.is_(None) & at))
        .where(or_(row.why.is_(None), row.why.not_in(NO_TRIP)))
        .order_by(row.at, row.id, event.id)
        # A calendar that two accounts share is in the copy twice
        .ext(distinct_on(row.at, row.id))
        .execution_options(populate_existing=True)
    )
    names = [name for name in TripView.model_fields if name != "event_id"]
    found = (await session.execute(query)).all()
    return [TripView(event_id=event_id, **{name: getattr(trip, name) for name in names}) for trip, event_id in found]
