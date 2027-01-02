"""
What you changed in Google (features §7, D84): a block you moved there is moved here and pinned; one you deleted goes.

Google decides. What the copy says is only a hint, as it may be older than Jess's last write: each block whose event
isn't where the block is gets its event read again, under the lock that keeps syncs and other writes away. Your change
is recorded with the event's words before and after, so undoing it in Activity puts the event back too.
"""

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict
from sqlalchemy import ColumnElement, and_, delete, exists, insert, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars import journal
from jess.commands.calendars.events import Providers
from jess.commands.calendars.jess_calendar import jess_calendar
from jess.commands.calendars.writes import Noted, WritableCalendar
from jess.commands.calendars.writing import hold_syncs
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.pace.changes import note_change
from jess.commands.secrets.client import SecretsClient
from jess.db.calendar_models import CalendarEventRow, CalendarSync
from jess.db.calendar_write_models import CalendarWrite
from jess.db.connection_models import CalendarRow
from jess.db.planning_models import AvoidedTime, PlannedBlock
from jess.db.user import require_user
from jess.jobs import defer, job
from jess.providers.problems import ProviderError
from jess.providers.writing import EventContent, KeptEvent
from jess.settings import get_settings

COMMAND = "blocks.follow_google"
# A block that ended before may have left the copy
_RECENT = timedelta(days=1)


class Followed(BaseModel):
    """Where a block's event is now in Google: at times, on a day alone, or nowhere."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    block_id: UUID
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    on_date: date | None = None

    @property
    def deleted(self) -> bool:
        return self.starts_at is None and self.on_date is None


class FollowGoogle(Command[None]):
    """
    The blocks you moved in Google, moved and pinned, and those you deleted there, removed.

    A deleted one's time is avoided for its task from then on. Nothing else is planned again.
    """

    command = COMMAND
    blocks: tuple[Followed, ...]

    async def apply(self, session: AsyncSession) -> Done[None]:
        from jess.commands.planning.cards import follow_blocks  # noqa: PLC0415 - travel uses this, and a plan travel
        from jess.commands.planning.passed import keep_moved_on  # noqa: PLC0415

        for each in self.blocks:
            this = PlannedBlock.id == each.block_id
            if not each.deleted:
                await keep_moved_on(session, each.block_id, each.starts_at)
                await note_change(session, each.block_id, each.starts_at, each.ends_at)
                values = each.model_dump(exclude={"block_id"}) | {"pinned": True}
                await session.execute(update(PlannedBlock).where(this).values(**values))
                continue
            gone = delete(PlannedBlock).where(this)
            row = PlannedBlock
            was = (await session.execute(gone.returning(row.item_id, row.starts_at, row.ends_at))).one_or_none()
            if was is not None and was.starts_at is not None:
                ids = {"id": uuid.uuid7(), "user_id": await require_user(session), "item_id": was.item_id}
                avoided = insert(AvoidedTime).values(**ids, starts_at=was.starts_at, ends_at=was.ends_at)
                await session.execute(avoided)
        await follow_blocks(session)
        deleted = sum(each.deleted for each in self.blocks)
        moved = len(self.blocks) - deleted
        said = [f"{verb} {_blocks(count)}" for verb, count in (("moved", moved), ("deleted", deleted)) if count]
        return Done(f"You {' and '.join(said)} in Google", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.planning.examples import example_blocks  # noqa: PLC0415 - it runs other commands

        moved, deleted = await example_blocks(session)
        starts_at = datetime(2027, 1, 9, 10, tzinfo=UTC)
        to = Followed(block_id=moved, starts_at=starts_at, ends_at=starts_at + timedelta(hours=1))
        return cls(blocks=(to, Followed(block_id=deleted)))


def _blocks(count: int) -> str:
    return "1 block" if count == 1 else f"{count} blocks"


async def follow_google(session: AsyncSession, client: SecretsClient, now: datetime) -> None:
    """Take over what you changed. Raises a `ProviderError` when an event can't be read: nothing is then changed."""
    calendar = await jess_calendar(session)
    if calendar is None:
        return
    await hold_syncs(session, {calendar.account_id})
    if not (elsewhere := await _elsewhere(session, calendar, now)):
        return
    providers = await Providers.of(session, client, {calendar.account_id})
    followed, writes = [], []
    for block in elsewhere:
        assert block.google_event_id is not None  # noqa: S101 - what `_elsewhere` asks for
        kept = await providers.read(calendar, block.google_event_id)
        if (to := _now_at(block, kept)) is None:
            continue
        followed.append(to)
        after = None if to.deleted or kept is None else kept.content
        if (write := await as_noted(session, calendar, block.google_event_id, after)) is not None:
            writes.append((write, None if after is None or kept is None else kept.etag))
    if not followed:
        return
    done = await execute(session, FollowGoogle(blocks=tuple(followed)), actor=Actor.YOU)
    if done.change_set_id is not None and writes:
        await journal.note_yours(session, done.change_set_id, writes, now)


def _is_there() -> ColumnElement[bool]:
    """The copy has the event at the block's own time."""
    event, block = CalendarEventRow, PlannedBlock
    days = and_(event.starts_on == block.on_date, event.ends_on == block.on_date + 1)
    same = or_(and_(event.starts_at == block.starts_at, event.ends_at == block.ends_at), days)
    this = and_(event.calendar_id == CalendarRow.id, event.external_id == block.google_event_id)
    return exists().where(this, same).correlate(CalendarRow, PlannedBlock)


async def _elsewhere(session: AsyncSession, calendar: WritableCalendar, now: datetime) -> list[PlannedBlock]:
    """The blocks whose event isn't where they are, in the copy, but for those a write under way may explain."""
    block, write = PlannedBlock, CalendarWrite
    under_way = exists().where(
        write.calendar_id == calendar.external_id, write.event_id == block.google_event_id, write.state == "open"
    )
    query = (
        select(block)
        .join(CalendarRow, CalendarRow.external_id == block.google_calendar_id)
        .join(CalendarSync, CalendarSync.calendar_id == CalendarRow.id)
        .where(CalendarRow.external_id == calendar.external_id)
        .where(CalendarSync.last_read_at.is_not(None), CalendarSync.problem.is_(None))
        .where(block.google_event_id.is_not(None), ~under_way, ~_is_there())
        .where(or_(block.ends_at > now - _RECENT, block.on_date >= (now - _RECENT).date()))
        .order_by(block.id)
        .execution_options(populate_existing=True)
    )
    return list((await session.execute(query)).scalars())


def _now_at(block: PlannedBlock, kept: KeptEvent | None) -> Followed | None:
    """None when it is where the block is, or says something Jess can't read."""
    if kept is None or kept.deleted:
        return Followed(block_id=block.id)
    event = kept.content
    if event is None:
        return None
    if event.starts_on is not None:
        return None if event.starts_on == block.on_date else Followed(block_id=block.id, on_date=event.starts_on)
    # An event without length is no time planned: the block stays until it has some
    if event.starts_at is None or event.ends_at is None or event.starts_at >= event.ends_at:
        return None
    if (event.starts_at, event.ends_at) == (block.starts_at, block.ends_at):
        return None
    return Followed(block_id=block.id, starts_at=event.starts_at, ends_at=event.ends_at)


async def as_noted(
    session: AsyncSession, calendar: WritableCalendar, event_id: str, after: EventContent | None
) -> Noted | None:
    """Your change as a write from what Jess left, `after` None once deleted. None when Jess never wrote the event."""
    writes = await journal.writes_of(session, calendar.external_id, event_id, None)
    last = next((journal.noted(row) for row in reversed(writes) if row.state == "done"), None)
    if last is None or last.after is None:
        return None
    etag = next(row.etag_after for row in reversed(writes) if row.state == "done")
    return Noted(uuid.uuid7(), calendar, event_id, last.after, after, etag)


@job(name=COMMAND)
async def follow(session: AsyncSession) -> None:
    """After a sync that found a block somewhere else (`queue_following`)."""
    client = SecretsClient(get_settings().secrets)
    try:
        await follow_google(session, client, datetime.now(UTC))
    except ProviderError:
        # The next sync, or the next replan, looks again
        return
    finally:
        await client.close()


async def queue_following(session: AsyncSession, external_id: str, now: datetime) -> None:
    """
    After a sync of the calendar: queue the job when a block of the Jess calendar isn't where its event is.

    What the sync found changed doesn't tell: an event written and deleted between two syncs was never in the copy.
    """
    calendar = await jess_calendar(session)
    if calendar is not None and calendar.external_id == external_id and await _elsewhere(session, calendar, now):
        await defer(session, follow)
