"""
One occurrence alone (features §3, tech §3.2): moved, skipped or its window changed, each changing only its row.

And the engine's own pass when an occurrence comes: the wake of each open occurrence queues `series.came`, which
creates the next ones and marks the missed ones (`series.advance`, actor system), so a series goes on by itself.
"""

from datetime import date, time
from typing import Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, model_validator
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import Status, get_item, quoted
from jess.commands.layer import Actor, ChangeSetRow, Command, CommandError, Done, NotFoundError, execute, recording
from jess.commands.series import clock
from jess.commands.series.commands import example_repeating
from jess.commands.series.engine import (
    Exception_,
    Kind,
    OccurrenceStatus,
    advance,
    oldest_open,
    said,
    said_at,
    top_up,
    zone_of,
)
from jess.commands.series.rules import comes_at
from jess.commands.series.views import OccurrenceView, occurrence_view
from jess.db.models import Item
from jess.db.series_models import Occurrence, Series
from jess.jobs import job


class OccurrenceNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such occurrence")


class OccurrenceClosedError(CommandError):
    code = "occurrence_closed"

    def __init__(self, title: str, occurrence: Occurrence) -> None:
        super().__init__(f"{quoted(title)} of {said(occurrence)} is no longer open")


async def _open_one(session: AsyncSession, occurrence_id: UUID) -> tuple[Occurrence, Series, Item]:
    query = select(Occurrence).where(Occurrence.id == occurrence_id).with_for_update()
    occurrence = (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()
    if occurrence is None:
        raise OccurrenceNotFoundError
    series = await session.get(Series, occurrence.series_id, populate_existing=True)
    assert series is not None  # noqa: S101 - a key
    item = await get_item(session, series.item_id)
    if occurrence.status != OccurrenceStatus.OPEN:
        raise OccurrenceClosedError(item.title, occurrence)
    return occurrence, series, item


async def _write(session: AsyncSession, occurrence: Occurrence, series: Series, **values: object) -> OccurrenceView:
    await session.execute(update(Occurrence).where(Occurrence.id == occurrence.id).values(**values))
    if series.kind == Kind.SCHEDULE:
        # The others stay as they are: only the series' next ones are added, if this was the last one ahead
        await top_up(session, series, clock.now())
    changed = await session.get(Occurrence, occurrence.id, populate_existing=True)
    assert changed is not None  # noqa: S101 - updated above
    return occurrence_view(changed)


async def _example_occurrence(session: AsyncSession) -> UUID:
    series = await example_repeating(session)
    occurrence = await oldest_open(session, series.item_id)
    assert occurrence is not None  # noqa: S101 - a series on a schedule has its next one
    return occurrence.id


class MoveOccurrence(Command[OccurrenceView]):
    """Move one occurrence to another day, and time; the series and every other occurrence stay."""

    command = "occurrences.move"
    occurrence_id: UUID
    due_on: date
    # None: sometime that day
    due_time: time | None = None

    async def apply(self, session: AsyncSession) -> Done[OccurrenceView]:
        occurrence, series, item = await _open_one(session, self.occurrence_id)
        due_at = comes_at(self.due_on, self.due_time, await zone_of(session, series))
        was = said(occurrence)
        moved = await _write(
            session,
            occurrence,
            series,
            due_on=self.due_on,
            due_time=self.due_time,
            due_at=due_at,
            exception=Exception_.MOVED,
        )
        summary = f"Moved {quoted(item.title)} of {was} to {said_at(self.due_on, self.due_time)}"
        return Done(summary, moved, space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        occurrence = await session.get(Occurrence, await _example_occurrence(session))
        assert occurrence is not None  # noqa: S101 - just made
        return cls(occurrence_id=occurrence.id, due_on=occurrence.due_on, due_time=time(18, 30))


class SkipOccurrence(Command[OccurrenceView]):
    """Skip one occurrence: it is recorded as skipped, and the next one keeps its date."""

    command = "occurrences.skip"
    occurrence_id: UUID

    async def apply(self, session: AsyncSession) -> Done[OccurrenceView]:
        occurrence, series, item = await _open_one(session, self.occurrence_id)
        skipped = await _write(session, occurrence, series, status=OccurrenceStatus.SKIPPED)
        summary = f"Skipped {quoted(item.title)} of {said(occurrence)}"
        return Done(summary, skipped, space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(occurrence_id=await _example_occurrence(session))


class Window(BaseModel):
    """An occurrence's flexible window: earliest, ideal and latest, each optional, in that order."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    earliest: AwareDatetime | None = None
    ideal: AwareDatetime | None = None
    latest: AwareDatetime | None = None

    @model_validator(mode="after")
    def _in_order(self) -> Self:
        given = [moment for moment in (self.earliest, self.ideal, self.latest) if moment is not None]
        if given != sorted(given):
            msg = "The window goes from earliest to ideal to latest"
            raise ValueError(msg)
        return self


class ChangeOccurrence(Command[OccurrenceView]):
    """Change one occurrence's window, which replaces the one it had; the others stay."""

    command = "occurrences.change"
    occurrence_id: UUID
    window: Window

    async def apply(self, session: AsyncSession) -> Done[OccurrenceView]:
        occurrence, series, item = await _open_one(session, self.occurrence_id)
        changed = await _write(
            session,
            occurrence,
            series,
            **self.window.model_dump(),
            exception=occurrence.exception or Exception_.CHANGED,
        )
        summary = f"Changed {quoted(item.title)} of {said(occurrence)}"
        return Done(summary, changed, space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        occurrence = await session.get(Occurrence, await _example_occurrence(session))
        assert occurrence is not None  # noqa: S101 - just made
        return cls(occurrence_id=occurrence.id, window=Window(earliest=occurrence.due_at, ideal=occurrence.due_at))


class AdvanceSeries(Command[int]):
    """The engine's pass on a series: its next occurrences created, the missed ones marked. Its value: rows written."""

    command = "series.advance"
    series_id: UUID

    async def apply(self, session: AsyncSession) -> Done[int]:
        query = select(Series).where(Series.id == self.series_id).with_for_update()
        series = (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()
        if series is None:
            return Done("Nothing to bring up to date", 0)
        item = await get_item(session, series.item_id)
        if item.status in {Status.DONE, Status.DROPPED}:
            return Done(f"{quoted(item.title)} is done or dropped: nothing to bring up to date", 0)
        written = await advance(session, series)
        return Done(f"Brought {quoted(item.title)} up to date", written, space_id=item.space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        series = await example_repeating(session, "Water the plants")
        # As if its occurrences were never created: the pass creates them
        async with recording(session, ChangeSetRow(actor=Actor.SYSTEM, summary="Cleared the example's occurrences")):
            await session.execute(delete(Occurrence).where(Occurrence.series_id == series.id))
        return cls(series_id=series.id)


@job(name="series.came")
async def occurrence_came(session: AsyncSession, occurrence_id: str) -> None:
    """An open occurrence came: bring its series up to date, once its wake was claimed."""
    series_id = (
        await session.execute(select(Occurrence.series_id).where(Occurrence.id == UUID(occurrence_id)))
    ).scalar_one_or_none()
    if series_id is not None:
        await execute(session, AdvanceSeries(series_id=series_id), actor=Actor.SYSTEM)
