"""
The time kept for each review in the Jess calendar (features §10): one event, at the routine's next time.

It is as long as the routine says: 30 minutes for the weekly one and 2 hours for the goals review, to start with.

It moves when that time does. Moved in Google, the review moves with it; deleted there, that review has no time kept,
and still comes. The planner leaves it free (`jess.commands.planning.taken`).

`reviews.keep_time` puts it right, as a job: when your hours, the routine or the calendar change, after each review, and
after a sync that found it elsewhere. A calendar that can't be written to is tried again at its next sync.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import DateTime, cast, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars import journal
from jess.commands.calendars.events import Providers
from jess.commands.calendars.jess_calendar import jess_calendar
from jess.commands.calendars.writes import CalendarWriteFailedError, EventWrite, WritableCalendar, new_event_id
from jess.commands.calendars.writing import hold_syncs, write_events
from jess.commands.followers import follow_tables
from jess.commands.layer import Actor, execute
from jess.commands.planning.following import as_noted
from jess.commands.reviews.kinds import ReviewKind, words_of
from jess.commands.reviews.time_commands import FollowReviewTime, FreeReviewTime, KeepReviewTime
from jess.commands.routines.shipped import shipped_routine
from jess.commands.runs.holds import holds_of
from jess.commands.runs.pausing import MoveRefusedError
from jess.commands.runs.registry import routine_named
from jess.commands.secrets.client import SecretsClient
from jess.commands.series import clock
from jess.db.calendar_models import CalendarEventRow
from jess.db.calendar_write_models import CalendarWrite
from jess.db.connection_models import CalendarRow
from jess.db.models import Change, ChangeSet
from jess.db.review_models import ReviewTime
from jess.db.routine_models import MadeRoutine
from jess.db.time_models import Routine, Wake
from jess.jobs import defer, job
from jess.providers.problems import ProviderError
from jess.providers.writing import EventContent, KeptEvent
from jess.settings import get_settings

JOB = "reviews.keep_time"
_MINUTE = timedelta(minutes=1)


@dataclass(frozen=True)
class NextReview:
    kind: ReviewKind
    # What its event is for: the calendar's own marks have it in the place of an item's
    routine_id: UUID
    routine: str
    # What the routine's schedule gives by itself, and where it runs
    for_at: datetime
    starts_at: datetime
    length: timedelta


async def next_review(session: AsyncSession, kind: ReviewKind, now: datetime) -> NextReview | None:
    """None: it is off, paused until you resume it, without a goal for the year, or running now."""
    if (review := await shipped_routine(session, words_of(kind).shipped)) is None or review.rests:
        return None
    assert review.length_min is not None  # noqa: S101 - `ck_made_routines_length`
    query = select(Wake.due_at, Routine.id).join(Routine, Routine.id == Wake.routine_id)
    found = (await session.execute(query.where(Routine.name == review.runs_as, Wake.run_id.is_(None)))).one_or_none()
    routine = await routine_named(session, review.runs_as)
    if found is None or routine is None:
        return None
    holds = await holds_of(session, found.id)
    starts_at = holds.next_shown(routine, found.due_at)
    if starts_at is None or starts_at <= now:
        return None
    length = timedelta(minutes=review.length_min)
    return NextReview(kind, review.id, review.runs_as, holds.natural(starts_at), starts_at, length)


async def keep_time(session: AsyncSession, client: SecretsClient, now: datetime) -> None:
    """Raises a `ProviderError` when the calendar can't be read, and nothing is changed then."""
    calendar = await jess_calendar(session)
    if calendar is None:
        return
    await hold_syncs(session, {calendar.account_id})
    for kind in ReviewKind:
        await _keep_one(session, client, calendar, kind, now)


async def _keep_one(
    session: AsyncSession, client: SecretsClient, calendar: WritableCalendar, kind: ReviewKind, now: datetime
) -> None:
    review = await next_review(session, kind, now)
    row = await _kept(session, kind, review, now)
    if row is not None and row.event_id is not None:
        # As it was found: a move that is refused rolls back, which would have the session read it again
        session.expunge(row)
        providers = await Providers.of(session, client, {calendar.account_id})
        event = await providers.read(calendar, row.event_id)
        if review is not None and row.for_at != review.for_at and await _has_none(session, kind, review.for_at):
            # The one to come was brought back after its own time was taken away: this one was for a later review
            review = None
        await _Kept(session, client, calendar, row, now).settle(event, review)
    elif row is None and review is not None and not await _undone(session, kind, review.for_at):
        await _write_new(session, client, calendar, review, now)


async def _kept(session: AsyncSession, kind: ReviewKind, review: NextReview | None, now: datetime) -> ReviewTime | None:
    """The one to come. One you deleted stands for its own review alone."""
    row = ReviewTime
    mine = row.event_id.is_not(None) | (row.for_at == (review.for_at if review else None))
    query = (
        select(row)
        .where(row.kind == kind, row.starts_at > now, mine)
        .order_by(row.event_id.is_(None), row.starts_at)
        .limit(1)
    )
    return (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()


async def _has_none(session: AsyncSession, kind: ReviewKind, for_at: datetime) -> bool:
    """You deleted that review's time, or undid it."""
    row = select(ReviewTime.id).where(ReviewTime.kind == kind, ReviewTime.for_at == for_at)
    return (await session.execute(select(row.exists()))).scalar_one() or await _undone(session, kind, for_at)


async def _undone(session: AsyncSession, kind: ReviewKind, for_at: datetime) -> bool:
    """You undid it in Activity: it isn't written again for that review."""
    undo = ChangeSet.__table__.alias("undo")
    was = cast(Change.after["for_at"].astext, DateTime(timezone=True))
    query = select(Change.id).join(undo, undo.c.undoes == Change.change_set_id)
    query = query.where(Change.table_name == "review_times", Change.before.is_(None), was == for_at)
    query = query.where(Change.after["kind"].astext == kind)
    return bool((await session.execute(select(query.exists()))).scalar_one())


async def _write_new(
    session: AsyncSession, client: SecretsClient, calendar: WritableCalendar, review: NextReview, now: datetime
) -> None:
    ends_at, event_id = review.starts_at + review.length, new_event_id()
    event = EventContent(
        item_id=review.routine_id, title=words_of(review.kind).title, starts_at=review.starts_at, ends_at=ends_at
    )
    command = KeepReviewTime(
        kind=review.kind,
        length_min=review.length // _MINUTE,
        for_at=review.for_at,
        starts_at=review.starts_at,
        ends_at=ends_at,
        calendar_id=calendar.external_id,
        event_id=event_id,
    )
    write = EventWrite(calendar, event_id, event)
    await write_events(session, client, [write], command, actor=Actor.JESS, now=now)


@dataclass(frozen=True)
class _Kept:
    """The time kept, brought to where it is to be, or the review to where you put it."""

    session: AsyncSession
    client: SecretsClient
    calendar: WritableCalendar
    row: ReviewTime
    now: datetime

    async def settle(self, event: KeptEvent | None, review: NextReview | None) -> None:
        row = self.row
        said = None if event is None or event.deleted else event.content
        if event is None or event.deleted:
            await self._follow(None, None, None)
        elif review is None:
            write = self._write(None, event)
            free = FreeReviewTime(time_id=row.id)
            await write_events(self.session, self.client, [write], free, actor=Actor.JESS, now=self.now)
        elif said is None or said.starts_at is None or said.ends_at is None:
            return  # whole days, or something Jess can't read: yours
        elif (said.starts_at, said.ends_at) != (row.starts_at, row.ends_at):
            if not await self._follow(review.routine, said, event.etag):
                await self._put(event, said, review)
        elif not _is_as(row, review):
            await self._put(event, said, review)

    def _write(self, content: EventContent | None, event: KeptEvent) -> EventWrite:
        assert self.row.event_id is not None  # noqa: S101 - what `keep_time` checks
        return EventWrite(self.calendar, self.row.event_id, content, etag=event.etag)

    async def _put(self, event: KeptEvent, said: EventContent, review: NextReview) -> None:
        """Where the review is, as long as you made it, until its routine says another length."""
        as_it_was = self.row.length_min == review.length // _MINUTE
        ends_at = review.starts_at + (self.row.ends_at - self.row.starts_at if as_it_was else review.length)
        to = said.model_copy(update={"starts_at": review.starts_at, "ends_at": ends_at})
        ids = {"was": self.row.id, "calendar_id": self.row.calendar_id, "event_id": self.row.event_id}
        times = {"for_at": review.for_at, "starts_at": review.starts_at, "ends_at": ends_at}
        ids |= {"kind": review.kind, "length_min": review.length // _MINUTE}
        if to == said:
            await execute(self.session, KeepReviewTime(**times, **ids), actor=Actor.JESS)
            return
        writes = [self._write(to, event)]
        await write_events(
            self.session, self.client, writes, KeepReviewTime(**times, **ids), actor=Actor.JESS, now=self.now
        )

    async def _follow(self, routine: str | None, said: EventContent | None, etag: str | None) -> bool:
        """What you did in Google. False: the review can't be at that time, so its event goes back."""
        assert self.row.event_id is not None  # noqa: S101 - what `keep_time` checks
        noted = await as_noted(self.session, self.calendar, self.row.event_id, said)
        times = {} if said is None else {"starts_at": said.starts_at, "ends_at": said.ends_at}
        # Only made longer or shorter, the review stays at its time
        moved = said is not None and said.starts_at != self.row.starts_at
        command = FollowReviewTime(time_id=self.row.id, routine=routine if moved else None, **times)
        try:
            done = await execute(self.session, command, actor=Actor.YOU)
        except MoveRefusedError:
            return False
        if done.change_set_id is not None and noted is not None:
            await journal.note_yours(self.session, done.change_set_id, [(noted, etag)], self.now)
        return True


@job(name=JOB)
async def keep_review_time(session: AsyncSession) -> None:
    client = SecretsClient(get_settings().secrets)
    try:
        await keep_time(session, client, clock.now())
    except ProviderError, CalendarWriteFailedError:
        return  # the calendar's next sync looks again
    finally:
        await client.close()


async def queue_time(session: AsyncSession) -> None:
    """The review's time may have changed, or its routine."""
    ships = select(MadeRoutine.id).where(MadeRoutine.shipped.in_([words_of(each).shipped for each in ReviewKind]))
    kept = select(ReviewTime.id).where(ReviewTime.event_id.is_not(None), ReviewTime.starts_at > clock.now())
    is_there = select(ships.exists() | kept.exists())
    if await jess_calendar(session) is not None and (await session.execute(is_there)).scalar_one():
        await defer(session, keep_review_time)


async def queue_time_after_sync(session: AsyncSession, now: datetime) -> None:
    """After a sync of the calendar: when there is no time for the next review, or its event isn't where it was."""
    calendar = await jess_calendar(session)
    if calendar is None:
        return
    for kind in ReviewKind:
        if await _is_wanted(session, kind, now):
            await defer(session, keep_review_time)
            return


async def _is_wanted(session: AsyncSession, kind: ReviewKind, now: datetime) -> bool:
    review = await next_review(session, kind, now)
    row = await _kept(session, kind, review, now)
    if row is None:
        return review is not None and not await _undone(session, kind, review.for_at)
    if row.event_id is None:
        return False
    return review is None or not _is_as(row, review) or not await _is_there(session, row)


def _is_as(row: ReviewTime, review: NextReview) -> bool:
    now = (review.for_at, review.starts_at, review.length // _MINUTE)
    return now == (row.for_at, row.starts_at, row.length_min)


async def _is_there(session: AsyncSession, row: ReviewTime) -> bool:
    """The copy has it at its time, or a write under way may explain that it doesn't."""
    event, write = CalendarEventRow, CalendarWrite
    copied = select(event.id).join(CalendarRow, CalendarRow.id == event.calendar_id)
    copied = copied.where(CalendarRow.external_id == row.calendar_id, event.external_id == row.event_id)
    copied = copied.where(event.starts_at == row.starts_at, event.ends_at == row.ends_at)
    under_way = select(write.id).where(
        write.calendar_id == row.calendar_id, write.event_id == row.event_id, write.state == "open"
    )
    return bool((await session.execute(select(copied.exists() | under_way.exists()))).scalar_one())


follow_tables(
    {
        "routines",
        "windows",
        "time_ranges",
        "settings",
        "trips",
        "made_routines",
        "routine_parts",
        "jess_calendars",
        "spaces",
    },
    queue_time,
)
