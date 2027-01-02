"""
What a finished or dropped task still had planned (features §7): its blocks to come go with it, in its change set.

Their events are deleted by a job right after, since finishing a task never waits for Google. The journal names the
same change set for them, so undoing it brings back the task, its blocks and their events together.
"""

from collections.abc import Collection
from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import ColumnElement, and_, delete, exists, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars import journal
from jess.commands.calendars.jess_calendar import jess_calendar
from jess.commands.calendars.writes import CalendarWriteFailedError, Reason
from jess.commands.calendars.writing import carry_out, hold_syncs
from jess.commands.layer import CHANGE_SET_SETTING, Actor, record_failure
from jess.commands.planning.blocks import delete_events
from jess.commands.planning.cards import follow_blocks
from jess.commands.planning.settled import IN_THE_WAY, close_open, settle
from jess.commands.secrets.client import SecretsClient
from jess.commands.series import clock
from jess.commands.undo import lock_undo
from jess.db.models import ChangeSet
from jess.db.planning_models import PlannedBlock
from jess.jobs import defer, defer_at, job
from jess.settings import get_settings

_FIRST_WAIT = timedelta(minutes=1)
# With each wait twice the one before: more than two days
_MOST_TRIES = 12


async def free_blocks(session: AsyncSession, item_ids: Collection[UUID]) -> None:
    """In the command that ends these items. A block under way stays, as it is where the time went."""
    await settle(session, item_ids)
    await close_open(session, [f"{IN_THE_WAY}{each}" for each in item_ids], over=True)
    row = PlannedBlock
    await _free(session, item_ids, or_(row.starts_at > clock.now(), row.on_date > clock.now().date()))


async def free_times(session: AsyncSession, item_ids: Collection[UUID], starts_at: datetime, ends_at: datetime) -> None:
    """In the command that keeps these items off a time: their blocks to come in it. One you pinned stays."""
    row = PlannedBlock
    there = row.starts_at > clock.now(), row.ends_at > starts_at, row.starts_at < ends_at
    await _free(session, item_ids, and_(*there, ~row.pinned))


async def _free(session: AsyncSession, item_ids: Collection[UUID], which: ColumnElement[bool]) -> None:
    row = PlannedBlock
    gone = delete(row).where(row.item_id.in_(item_ids), which).returning(row.google_event_id)
    events = sorted(each for each in (await session.execute(gone)).scalars() if each is not None)
    await follow_blocks(session)
    if not events:
        return
    named = text("SELECT current_setting(:name)")
    change_set_id = (await session.execute(named, {"name": CHANGE_SET_SETTING})).scalar_one()
    await defer(session, delete_freed, change_set_id=change_set_id, event_ids=events)


@job(name="blocks.delete_freed")
async def delete_freed(session: AsyncSession, change_set_id: str, event_ids: list[str], tries: int = 0) -> None:
    client = SecretsClient(get_settings().secrets)
    now = datetime.now(UTC)
    try:
        await delete_events_of(session, client, UUID(change_set_id), event_ids, now)
    except CalendarWriteFailedError as error:
        if tries < _MOST_TRIES:
            again = {"change_set_id": change_set_id, "event_ids": event_ids, "tries": tries + 1}
            await defer_at(session, now + _FIRST_WAIT * 2**tries, delete_freed, **again)
            return
        summary = "Couldn't delete the events of blocks that are gone"
        await record_failure(session, actor=Actor.JESS, summary=summary, failure=str(error))
    finally:
        await client.close()


async def delete_events_of(
    session: AsyncSession, client: SecretsClient, change_set_id: UUID, event_ids: Collection[str], now: datetime
) -> None:
    """Delete them as the change set's own writes, unless it was undone. One you changed since is yours, and stays."""
    await lock_undo(session, change_set_id)
    undone = select(exists().where(ChangeSet.undoes == change_set_id))
    if (await session.execute(undone)).scalar_one():
        return
    # Those it deleted already: a run's turn may have written others in the same change set
    gone = {row.event_id for row in await journal.written_by(session, change_set_id) if row.after is None}
    if not (left := set(event_ids) - gone):
        return
    if (calendar := await jess_calendar(session)) is None:
        return
    await hold_syncs(session, {calendar.account_id})

    async def finish() -> tuple[UUID, None]:
        return change_set_id, None

    while writes := await delete_events(session, calendar, left):
        try:
            await carry_out(session, client, writes, finish, now)
        except CalendarWriteFailedError as error:
            if error.reason is not Reason.CHANGED or error.event_id not in left or error.left:
                raise
            left.discard(error.event_id)
        else:
            return
