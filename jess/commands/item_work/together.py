"""
Jess's part of a task you do together (features §9a), prepared before its time.

In the night before, or as soon as it is planned when that is later. Once, and again only when the task says something else. What came of it is kept in `together_tasks`, for the chat that
the task's time opens (`jess.chat.together`), which is told when one is open already.
"""

import uuid
from dataclasses import asdict, dataclass
from datetime import datetime, time, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import exists, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import zone_or_utc
from jess.commands.item_work.holding import read_known
from jess.commands.items.common import OPEN_STATUSES, DoneKind, Owner, get_item, words_digest
from jess.commands.series import clock
from jess.db.item_work_models import ItemWork
from jess.db.models import Change, Item, PlannedBlock
from jess.db.time_models import Run
from jess.db.together_models import TogetherTask
from jess.db.user import require_user

_AT = time(1)
# For what starts just after that hour, the night before is the one of the day before
_BEFORE = timedelta(hours=1)
_FURTHEST = timedelta(days=2)


@dataclass(frozen=True)
class Prepared:
    """As `TogetherTask` has it."""

    makes: str
    made: str
    says: str
    line: str


def prepares_from(starts_at: datetime, zone: ZoneInfo) -> datetime:
    day = (starts_at - _BEFORE).astimezone(zone)
    night = datetime.combine(day.date(), _AT, zone)
    return night if night <= day else night - timedelta(days=1)


async def prepare_next(session: AsyncSession) -> None:
    """Start what is to be prepared by now. It is held, or stopped, by what holds any work on a task (`keeping_up`)."""
    now, zone = clock.now(), await zone_or_utc(session)
    block = PlannedBlock
    query = select(Item, block.starts_at).join(block, block.item_id == Item.id)
    query = query.where(Item.owner == Owner.TOGETHER, Item.done_kind == DoneKind.FINITE, Item.state == "active")
    query = query.where(Item.status.in_(OPEN_STATUSES), block.starts_at > now, block.starts_at <= now + _FURTHEST)
    query = query.where(~exists().where(ItemWork.item_id == Item.id, ItemWork.state != "ended"))
    found = (await session.execute(query.order_by(block.starts_at, Item.id))).all()
    due = {item.id: item for item, starts_at in found if starts_at and prepares_from(starts_at, zone) <= now}
    if not due:
        return
    known = await read_known(session, due)
    for item in due.values():
        occurrence = known.next_occurrence(item.id)
        row = await row_of(session, item.id, occurrence)
        if row.digest == (digest := words_digest(item)) and not await _was_let_go(session, item.id, occurrence):
            continue
        await session.execute(update(TogetherTask).where(TogetherTask.id == row.id).values(digest=digest))
        values = {"id": uuid.uuid7(), "user_id": row.user_id, "item_id": item.id, "occurrence_id": occurrence}
        # Before the time of a repeating one came, and it ends none
        values |= {"prepares": True, "together": True, "off_schedule": known.repeats(item.id)}
        await session.execute(insert(ItemWork).values(**values).on_conflict_do_nothing())


async def _was_let_go(session: AsyncSession, item_id: UUID, occurrence_id: UUID | None) -> bool:
    """Its last preparation never ended by itself: the task was closed, or no longer done together, meanwhile."""
    last = select(ItemWork.let_go).where(ItemWork.item_id == item_id, ItemWork.together)
    last = last.where(ItemWork.occurrence_id.is_not_distinct_from(occurrence_id))
    return bool(await session.scalar(last.order_by(ItemWork.id.desc()).limit(1)))


async def row_of(session: AsyncSession, item_id: UUID, occurrence_id: UUID | None) -> TogetherTask:
    """Made the first time, and held."""
    values = {"id": uuid.uuid7(), "user_id": await require_user(session), "item_id": item_id}
    new = insert(TogetherTask).values(**values, occurrence_id=occurrence_id)
    await session.execute(new.on_conflict_do_nothing())
    query = select(TogetherTask).where(
        TogetherTask.item_id == item_id, TogetherTask.occurrence_id.is_not_distinct_from(occurrence_id)
    )
    return (await session.scalars(query.with_for_update().execution_options(populate_existing=True))).one()


async def keep_prepared(session: AsyncSession, work: ItemWork, prepared: Prepared) -> None:
    await _keep(session, work, asdict(prepared) | {"failed": None})


async def keep_failed(session: AsyncSession, work: ItemWork, why: str) -> None:
    await _keep(session, work, {"makes": None, "made": None, "says": None, "line": None, "failed": why})


async def _keep(session: AsyncSession, work: ItemWork, values: dict[str, str | None]) -> None:
    from jess.chat.together import tell  # noqa: PLC0415 - the chats use the commands

    row = await row_of(session, work.item_id, work.occurrence_id)
    if await _wrote_it(session, work):
        # Its own words in the task are no change to prepare again for
        values = values | {"digest": words_digest(await get_item(session, work.item_id))}
    await session.execute(update(TogetherTask).where(TogetherTask.id == row.id).values(run_id=work.run_id, **values))
    await session.refresh(row)
    if row.chat_id is not None:
        await tell(session, row)


async def _wrote_it(session: AsyncSession, work: ItemWork) -> bool:
    wrote = select(Change.id).join(Run, Run.change_set_id == Change.change_set_id)
    wrote = wrote.where(Run.id == work.run_id, Change.table_name == "items", Change.row_id == work.item_id)
    return (await session.execute(wrote.limit(1))).first() is not None
