"""Which tasks of a day are looked at: yours, still to do, held by nothing, and not looked at already as they are."""

import hashlib
import json
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import and_, exists, func, insert, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.days import starts
from jess.commands.costs.ledger import Purpose, limit_reached
from jess.commands.item_work.holding import read_known
from jess.commands.items.common import DoneKind, Owner, Status
from jess.commands.models.roles import Role
from jess.commands.series import clock
from jess.db.item_models import Item
from jess.db.planning_models import PlannedBlock
from jess.db.research_models import TaskResearch
from jess.db.time_models import Run
from jess.db.user import require_user

NAME = "tasks.research"
# What was found less long ago still holds, whatever changed in the task
_RECENT = timedelta(days=14)
_OVER = (Status.DONE.value, Status.DROPPED.value)


@dataclass(frozen=True)
class ToLookUp:
    """The tasks with room to look things up, and those that a spending limit leaves out."""

    now: Sequence[Item]
    limited: Sequence[Item]


def digest_of(item: Item) -> str:
    return hashlib.sha256(json.dumps([item.title, item.body]).encode()).hexdigest()


async def to_look_up(session: AsyncSession, day: date, zone: ZoneInfo) -> ToLookUp:
    """Of the tasks planned that day, what is over by now left out."""
    found = await _planned(session, day, zone)
    known = await read_known(session, [each.id for each in found])
    seen = await _seen(session, [each.id for each in found])
    wanted = [each for each in found if known.held_by(each.id) is None and not seen.has(each)]
    # No model is called, so its own run is still to come
    purposes = [(each, Purpose(Role.CLASSIFIER, item_id=each.id, routine=NAME)) for each in wanted]
    limited = [each for each, purpose in purposes if await limit_reached(session, purpose) is not None]
    return ToLookUp([each for each in wanted if each not in limited], limited)


async def _planned(session: AsyncSession, day: date, zone: ZoneInfo) -> Sequence[Item]:
    since, until = starts(day, zone), starts(day + timedelta(days=1), zone)
    at_a_time = and_(
        PlannedBlock.starts_at >= since, PlannedBlock.starts_at < until, PlannedBlock.ends_at > clock.now()
    )
    planned = exists().where(PlannedBlock.item_id == Item.id, or_(PlannedBlock.on_date == day, at_a_time))
    query = select(Item).where(planned, Item.owner == Owner.YOU, Item.done_kind == DoneKind.FINITE)
    query = query.where(Item.state == "active", Item.status.not_in(_OVER)).order_by(Item.id)
    return (await session.scalars(query)).all()


@dataclass(frozen=True)
class _Seen:
    as_it_was: frozenset[tuple[UUID, str]]
    # Being looked at, or with a report that is recent
    whatever_it_says: frozenset[UUID]

    def has(self, item: Item) -> bool:
        return item.id in self.whatever_it_says or (item.id, digest_of(item)) in self.as_it_was


async def _seen(session: AsyncSession, item_ids: list[UUID]) -> _Seen:
    """What failed, or a limit stopped, is looked at again the next time."""
    query = select(TaskResearch).where(TaskResearch.item_id.in_(item_ids))
    rows = (await session.scalars(query.where(TaskResearch.state.in_(("looking", "nothing", "done"))))).all()
    after = clock.now() - _RECENT
    return _Seen(
        frozenset((each.item_id, each.digest) for each in rows),
        frozenset(
            each.item_id
            for each in rows
            if each.state == "looking" or (each.state == "done" and each.ended_at is not None and each.ended_at > after)
        ),
    )


async def claim(session: AsyncSession, item: Item, run_id: UUID, day: date) -> None:
    values = {"user_id": await require_user(session), "item_id": item.id, "run_id": run_id, "for_day": day}
    await session.execute(insert(TaskResearch).values(id=uuid.uuid7(), digest=digest_of(item), **values))


async def let_go_of_cut(session: AsyncSession) -> None:
    """A run that ended without saying how, as when Jess restarted: its task is looked at again."""
    over = select(Run.id).where(Run.id == TaskResearch.run_id, Run.status != "running")
    query = update(TaskResearch).where(TaskResearch.state == "looking", over.exists())
    await session.execute(query.values(state="failed", ended_at=func.now()))
