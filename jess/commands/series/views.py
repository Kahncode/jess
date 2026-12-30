"""How a repeating item shows: its series, and its occurrences, read for a whole page of items at once."""

from collections.abc import Sequence
from datetime import date, datetime, time, timedelta
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import ColumnElement, case, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.series import clock
from jess.commands.series.engine import Exception_ as OccurrenceException
from jess.commands.series.engine import IfMissed, Kind, OccurrenceStatus, ZoneMode, active_series
from jess.commands.series.rules import Unit
from jess.db.series_models import Occurrence, Series

# The most occurrences an item's page shows of each: the late ones, the oldest first, the ones to come, the soonest
# first, and those no longer open, the newest first
PAGE_OCCURRENCES = 50
# The longest a day lasts, when summer time ends
LONGEST_DAY = timedelta(hours=25)


class OccurrenceView(BaseModel):
    id: UUID
    series_id: UUID
    # The day and time the series gave it, which moving it keeps
    scheduled_on: date
    scheduled_time: time | None
    due_on: date
    # None: sometime that day
    due_time: time | None
    due_at: datetime
    earliest: datetime | None
    ideal: datetime | None
    latest: datetime | None
    status: OccurrenceStatus
    exception: OccurrenceException | None
    done_at: datetime | None


class SeriesView(BaseModel):
    id: UUID
    item_id: UUID
    kind: Kind
    rule: str | None
    every: int | None
    unit: Unit | None
    starts_on: date
    # The local times of its days, in order, one at most after it was last done; none: sometime that day
    times: list[time]
    zone_mode: ZoneMode
    time_zone: str | None
    if_missed: IfMissed | None


class Coming(BaseModel):
    """A time a schedule would come."""

    on: date
    # None: sometime that day
    at: time | None


def occurrence_view(occurrence: Occurrence) -> OccurrenceView:
    return OccurrenceView.model_validate(occurrence, from_attributes=True)


def series_view(series: Series) -> SeriesView:
    return SeriesView.model_validate(series, from_attributes=True)


async def current_occurrences(session: AsyncSession, item_ids: Sequence[UUID]) -> dict[UUID, OccurrenceView]:
    """Each repeating item's oldest open occurrence, in one query: what its lists show, and what ticking it finishes."""
    query = (
        select(Series.item_id, Occurrence)
        .join(Series, Series.id == Occurrence.series_id)
        .where(Series.item_id.in_(item_ids), Series.stopped_at.is_(None), Occurrence.status == OccurrenceStatus.OPEN)
        .order_by(Series.item_id, Occurrence.due_at, Occurrence.id)
        .ext(distinct_on(Series.item_id))
    )
    return {item_id: occurrence_view(occurrence) for item_id, occurrence in await session.execute(query)}


class Repeating(BaseModel):
    """An item's repeat: its active series, and its occurrences of every series: the open ones, then the others."""

    series: SeriesView | None
    occurrences: list[OccurrenceView]


def _late(now: datetime) -> ColumnElement[bool]:
    """Whether an occurrence's time has passed: with no time, once its day is over, however long the day was."""
    return Occurrence.due_at < case((Occurrence.due_time.is_(None), now - LONGEST_DAY), else_=now)


async def repeating(session: AsyncSession, item_id: UUID) -> Repeating:
    series = await active_series(session, item_id)
    # Each apart: several times a day, the late ones would leave no room for the next, nor those to come for the past
    of_item = select(Occurrence).join(Series, Series.id == Occurrence.series_id).where(Series.item_id == item_id)
    is_open, late = Occurrence.status == OccurrenceStatus.OPEN, _late(clock.now())
    to_do = of_item.order_by(Occurrence.due_at, Occurrence.id).limit(PAGE_OCCURRENCES)
    past = of_item.where(~is_open).order_by(Occurrence.due_at.desc(), Occurrence.id.desc()).limit(PAGE_OCCURRENCES)
    pages = (to_do.where(is_open, late), to_do.where(is_open, ~late), past)
    found = [occurrence for page in pages for occurrence in await session.scalars(page)]
    return Repeating(
        series=None if series is None else series_view(series), occurrences=[occurrence_view(o) for o in found]
    )
