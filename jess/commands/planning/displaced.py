"""The blocks Jess moved because an appointment came on them, reported in one line with its undo (features §7)."""

from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.calendars.days import times_of, touches, zone_or_utc
from jess.commands.items.common import OPEN_STATUSES
from jess.commands.planning.result import When
from jess.commands.planning.writing import WritePlan
from jess.db.calendar_models import CalendarEventRow
from jess.db.item_models import Item
from jess.db.models import Change, ChangeSet
from jess.db.planning_models import PlannedBlock, PlanRun
from jess.providers.events import Period, Reply


class DisplacedBlock(BaseModel):
    block_id: UUID
    item_id: UUID
    title: str
    was: When
    now: When


class Displaced(BaseModel):
    """What was moved together, undone as one."""

    change_set_id: UUID
    at: datetime
    # The titles of what is there now, which may be someone else's words
    by: list[str]
    blocks: list[DisplacedBlock]


async def read_displaced(session: AsyncSession, since: datetime, now: datetime) -> list[Displaced]:
    """Those since the last replan, still where Jess put them, to come and not undone. The latest first."""
    undo, made = aliased(ChangeSet), ChangeSet
    query = (
        select(made.id, made.created_at, Change.before, PlannedBlock, Item.title)
        .join(Change, (Change.change_set_id == made.id) & (Change.table_name == "blocks"))
        .join(PlannedBlock, PlannedBlock.id == Change.row_id)
        .join(Item, Item.id == PlannedBlock.item_id)
        .where(made.command == WritePlan.command, made.actor == "jess", made.created_at > since)
        .where(~exists().where(undo.undoes == made.id), ~exists().where(PlanRun.change_set_id == made.id))
        # Moved, neither added nor removed
        .where(Change.before.is_not(None), Change.after.is_not(None))
        .where(PlannedBlock.starts_at > now, Item.status.in_(OPEN_STATUSES))
        .order_by(made.id.desc(), PlannedBlock.starts_at)
    )
    found: dict[tuple[UUID, datetime], list[DisplacedBlock]] = defaultdict(list)
    seen = set[UUID]()
    for change_set_id, at, before, block, title in await session.execute(query):
        # Moved again since, by the later one
        if before is None or block.id in seen or not {"starts_at", "ends_at"} & before.keys():
            continue
        seen.add(block.id)
        here = {"starts_at": block.starts_at, "ends_at": block.ends_at}
        was = When.model_validate(here | {name: before[name] for name in here if name in before})
        ids = {"block_id": block.id, "item_id": block.item_id}
        found[change_set_id, at].append(DisplacedBlock(**ids, title=title, was=was, now=When.model_validate(here)))
    return [
        Displaced(change_set_id=change_set_id, at=at, by=await _on(session, blocks), blocks=blocks)
        for (change_set_id, at), blocks in found.items()
        if not await _moved_since(session, change_set_id, blocks)
    ]


async def _moved_since(session: AsyncSession, change_set_id: UUID, blocks: Sequence[DisplacedBlock]) -> bool:
    """You, or another plan, changed one of them after: they aren't where this left them, and it can't be undone."""
    later = select(Change.id).where(
        Change.table_name == "blocks",
        Change.row_id.in_([each.block_id for each in blocks]),
        Change.change_set_id > change_set_id,
    )
    return (await session.execute(later.limit(1))).first() is not None


async def _on(session: AsyncSession, blocks: Sequence[DisplacedBlock]) -> list[str]:
    """What keeps you busy at the times they had, by when it starts."""
    row, zone = CalendarEventRow, await zone_or_utc(session)
    at = [touches(Period(starts_at=each.was.starts_at, ends_at=each.was.ends_at), zone) for each in blocks]
    mine = or_(row.reply.is_(None), row.reply != Reply.DECLINED)
    query = select(row).where(or_(*at), row.busy, ~row.made_by_jess, mine).order_by(row.id)
    events = sorted((await session.execute(query)).scalars(), key=lambda each: times_of(each, zone))
    return list(dict.fromkeys(each.title for each in events))
