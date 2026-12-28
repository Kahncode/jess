"""How a repeating item shows: its series, and its occurrences, read for a whole page of items at once."""

from collections.abc import Sequence
from datetime import date, datetime, time
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.series.engine import Exception_ as OccurrenceException
from jess.commands.series.engine import IfMissed, Kind, OccurrenceStatus, ZoneMode, active_series
from jess.commands.series.rules import Unit
from jess.db.series_models import Occurrence, Series

# The most occurrences an item's page shows, of the open ones, the soonest first, and of the others, the newest first
PAGE_OCCURRENCES = 50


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


async def repeating(session: AsyncSession, item_id: UUID) -> Repeating:
    series = await active_series(session, item_id)
    # The two apart: several times a day, those to come would leave no room for the past
    of_item = select(Occurrence).join(Series, Series.id == Occurrence.series_id).where(Series.item_id == item_id)
    is_open = Occurrence.status == OccurrenceStatus.OPEN
    to_do = of_item.where(is_open).order_by(Occurrence.due_at, Occurrence.id).limit(PAGE_OCCURRENCES)
    past = of_item.where(~is_open).order_by(Occurrence.due_at.desc(), Occurrence.id.desc()).limit(PAGE_OCCURRENCES)
    found = [*await session.scalars(to_do), *await session.scalars(past)]
    return Repeating(
        series=None if series is None else series_view(series), occurrences=[occurrence_view(o) for o in found]
    )
