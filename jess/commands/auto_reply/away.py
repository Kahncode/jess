"""The time off an automatic reply is for: its event, and when it was when the reply was asked for (features §7b)."""

from datetime import date, datetime
from typing import Self
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import times_of
from jess.db.auto_reply_models import AutoReplyTie
from jess.db.time_off_models import TimeOff


class Away(BaseModel):
    """At times or on whole days, as the event says: compared as it is, whatever your time zone is by then."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    calendar_id: str
    event_id: str
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    starts_on: date | None = None
    ends_on: date | None = None

    @classmethod
    def of(cls, row: TimeOff | AutoReplyTie) -> Self:
        return cls.model_validate({name: getattr(row, name) for name in cls.model_fields})


async def away_during(
    session: AsyncSession, space_id: UUID, starts_at: datetime, ends_at: datetime, zone: ZoneInfo
) -> Away | None:
    """The space's time off that shares some of this time, the first one. None: the reply follows nothing."""
    rows = (
        await session.execute(select(TimeOff).where(TimeOff.space_id == space_id, TimeOff.ended_at.is_(None)))
    ).scalars()
    found = [(times_of(row, zone), row) for row in rows]
    shared = [(begins, row.id, row) for (begins, ends), row in found if begins < ends_at and starts_at < ends]
    return Away.of(min(shared, key=lambda each: each[:2])[2]) if shared else None


async def time_off_of(session: AsyncSession, space_id: UUID, away: Away, zone: ZoneInfo) -> TimeOff | None:
    """As it is now. None: its event is gone, also when the row stays as it had begun."""
    query = select(TimeOff).where(
        TimeOff.calendar_id == away.calendar_id, TimeOff.event_id == away.event_id, TimeOff.space_id == space_id
    )
    row = (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()
    # One cut short has its new times, over by when it ended
    gone = row is not None and row.ended_at is not None and times_of(row, zone)[1] > row.ended_at
    return None if gone else row
