"""
What arrives between two replans (features §7): a new task, or an appointment on top of a block. It queues `plan.keep_up`.

Only a new task for the planned weeks takes their free time (D111): one due by their end, or chosen as an objective of
theirs, which is what saying "this week" does. The others wait for the next replan.

Nothing is planned by itself before your first replan. What was looked at is remembered, so once is all: undoing what
Jess did, or saying no, isn't followed by the same again.
"""

import uuid
from collections.abc import Collection, Iterable
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, exists, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.markers import changes_marker
from jess.commands.planning.allowed import DuringOff
from jess.commands.planning.beside import Conflict, conflicts_among
from jess.commands.planning.gathering import Horizon, in_weeks, task_block
from jess.commands.planning.result import RefusedError
from jess.commands.planning.sources import read_blocks
from jess.commands.planning.taken import for_every_space, taken_time
from jess.commands.planning.tasks import Wanted, read_wanted
from jess.commands.scheduling import spans
from jess.commands.scheduling.inheritance import read_placed
from jess.commands.series import clock
from jess.commands.time_off.off import off_times
from jess.commands.zones import NoTimeZoneError
from jess.db.planning_models import NewTask, PlanRun, SeenConflict
from jess.db.user import require_user
from jess.jobs import defer_at
from jess.solver.types import Priority

JOB = "plan.keep_up"
# After you add a task, so that undoing it, or giving it more details, comes first
WAIT = timedelta(seconds=15)
_WAITING = text(
    "SELECT EXISTS (SELECT 1 FROM procrastinate_jobs WHERE task_name = :task AND status = 'todo'"
    " AND (scheduled_at IS NULL OR scheduled_at <= :by))"
)


async def is_planning(session: AsyncSession) -> bool:
    """Whether there was a replan: before it, there is no plan to keep up."""
    query = select(exists().where(PlanRun.kind == "replan", PlanRun.status == "planned"))
    return bool((await session.execute(query)).scalar_one())


async def queue(session: AsyncSession, wait: timedelta = timedelta()) -> None:
    """One job soon is enough: it looks at everything there is when it runs. A check that tries again later isn't one."""
    from jess.commands.planning.keeping import keep_up  # noqa: PLC0415 - it reads what is here

    if not await is_planning(session):
        return
    now = clock.now()
    if not (await session.execute(_WAITING, {"task": JOB, "by": now + WAIT})).scalar_one():
        await defer_at(session, now + wait, keep_up)


async def note_new(session: AsyncSession, item_id: UUID) -> None:
    """In the command that adds an item: it is planned by itself once it has a length and nothing holds it."""
    values = {"item_id": item_id, "user_id": await require_user(session)}
    await session.execute(insert(NewTask).values(**values).on_conflict_do_nothing())
    await queue(session, WAIT)


async def look_again(session: AsyncSession, item_id: UUID) -> None:
    """In the command that changes an item: a new one may be ready now."""
    if (await session.execute(select(exists().where(NewTask.item_id == item_id)))).scalar_one():
        await queue(session, WAIT)


async def new_tasks(session: AsyncSession) -> list[UUID]:
    """The oldest first."""
    return list((await session.execute(select(NewTask.item_id).order_by(NewTask.item_id))).scalars())


async def looked_at(session: AsyncSession, item_ids: Collection[UUID]) -> None:
    await session.execute(delete(NewTask).where(NewTask.item_id.in_(item_ids)))


async def seen(session: AsyncSession, now: datetime) -> frozenset[str]:
    """The conflicts Jess dealt with already, by their keys."""
    await session.execute(delete(SeenConflict).where(SeenConflict.until <= now))
    return frozenset((await session.execute(select(SeenConflict.key))).scalars())


async def note_seen(session: AsyncSession, conflicts: Collection[Conflict], *, asked: bool = False) -> None:
    user_id = await require_user(session)
    for each in conflicts:
        values = {"id": uuid.uuid7(), "user_id": user_id, "until": task_block(each.block).ends_at}
        key = asked_key(each.key) if asked else each.key
        await session.execute(insert(SeenConflict).values(key=key, **values).on_conflict_do_nothing())


def asked_key(key: str) -> str:
    return f"asked:{key}"


async def queue_after_sync(session: AsyncSession, now: datetime) -> None:
    """
    After an account's sync: queue the job when a block is on something Jess hasn't dealt with, or a new task is ready.

    Read from the copy, so a sync cut short, a restart or a calendar that comes back changes nothing. Nothing is queued
    while a calendar can't be read.
    """
    if not await is_planning(session) or await changes_marker(session) is None:
        return
    try:
        horizon = await Horizon.read(session, now)
        news = await _ready(session, horizon) or await _on_something_new(session, horizon, now)
    except NoTimeZoneError, RefusedError:
        return
    if news:
        await queue(session)


async def _ready(session: AsyncSession, horizon: Horizon) -> bool:
    if not (new := await new_tasks(session)):
        return False
    return bool(ready_among(new, await read_wanted(session, horizon.first, horizon.weeks, horizon.zone), horizon))


def ready_among(new: Collection[UUID], wanted: Iterable[Wanted], horizon: Horizon) -> list[UUID]:
    """The new tasks to look at now: each is for these weeks, has a length, and nothing holds it. The others stay new."""
    known = {each.id for each in wanted if each.estimate is not None and _for_these_weeks(each, horizon)}
    return [each for each in new if each in known]


def _for_these_weeks(wanted: Wanted, horizon: Horizon) -> bool:
    return wanted.objective is not None or (wanted.due_at is not None and wanted.due_at <= horizon.ends_at)


async def _on_something_new(session: AsyncSession, horizon: Horizon, now: datetime) -> bool:
    blocks = await read_blocks(session, (), horizon.starts_at, now.astimezone(horizon.zone).date())
    here = [each for each in blocks if in_weeks(each, horizon)]
    if not here:
        return False
    busy = for_every_space(await taken_time(session, horizon.starts_at, horizon.ends_at))
    off = await off_times(session, spans.Span(horizon.starts_at, horizon.ends_at), horizon.zone)
    wanted = await read_wanted(session, horizon.first, horizon.weeks, horizon.zone) if off.found else ()
    during = DuringOff(off, {each.id: each for each in wanted})
    closed = {each.id: during.closed(each) for each in await read_placed(session, {each.item_id for each in here})}
    found = conflicts_among(here, busy, now, closed)
    return not {each.key for each in found} <= await seen(session, now)


def order_of(wanted: Wanted) -> tuple[bool, float, UUID]:
    """The urgent ones first, then those due first, then the oldest."""
    due = wanted.due_at.timestamp() if wanted.due_at else float("inf")
    return wanted.priority is not Priority.URGENT, due, wanted.id
