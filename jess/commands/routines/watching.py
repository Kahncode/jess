"""
Starting routines on what happens (tech §3.13): the worker's loop looks, at least once a minute.

Each routine that is on and starts on an event has a watch, from when it was turned on, changed, resumed or brought back
by an undo: nothing before that starts it. The change set that did it writes the watch (`follow_watches`). What it finds
is kept once for each routine, so the same event never starts it twice, an outage or not.
Those that wait make the routine's wake due: one run takes them all.
"""

import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.followers import follow_tables
from jess.commands.routines.condition_events import look
from jess.commands.routines.events import Happened, happened
from jess.commands.routines.rows import list_routines, routine_of
from jess.commands.routines.schedule import ConditionMet, StartsOn, WhenHappens
from jess.commands.routines.spec import RoutineView
from jess.commands.runs.holds import routine_holds
from jess.db.routine_models import RoutineEvent, RoutineWatch
from jess.db.time_models import Routine, Run, Wake
from jess.db.user import require_user

# After an outage longer than this, what is older is history
LOOKS_BACK = timedelta(days=30)


async def watch_events(session: AsyncSession, now: datetime) -> None:
    routines = {each.runs_as: each for each in await list_routines(session) if _watched(each)}
    if not routines:
        return
    query = select(Routine).where(Routine.name.in_(routines)).execution_options(populate_existing=True)
    holds = await routine_holds(session)
    for row in (await session.execute(query)).scalars().all():
        routine = routines[row.name]
        await _look(session, routine, now, paused=holds[row.id].paused_at(now) is not None)
        await _start(session, row, routine.id)


async def follow_watches(session: AsyncSession) -> None:
    """A watch from now for each that has none for what starts it. One that is off, or starts at a time, has none."""
    watched = {
        each.id: each.schedule.event
        for each in await list_routines(session)
        if _watched(each) and isinstance(each.schedule, WhenHappens)
    }
    rows = await session.execute(select(RoutineWatch.routine_id, RoutineWatch.watches))
    kept = {each.routine_id: each.watches for each in rows}
    if gone := kept.keys() - watched.keys():
        await session.execute(delete(RoutineWatch).where(RoutineWatch.routine_id.in_(gone)))
        waiting = RoutineEvent.routine_id.in_(gone) & RoutineEvent.run_id.is_(None)
        await session.execute(delete(RoutineEvent).where(waiting))
    now = (await session.execute(select(func.now()))).scalar_one()
    for routine_id, event in watched.items():
        if kept.get(routine_id) != event.model_dump_json():
            await _watch_from(session, routine_id, event, now)


follow_tables({"made_routines", "routines"}, follow_watches)


async def _watch_from(session: AsyncSession, routine_id: UUID, event: StartsOn, now: datetime) -> None:
    """Nothing before now starts it: what waits goes too."""
    await session.execute(delete(RoutineEvent).where(_waiting(routine_id)))
    state = (await look(session, event, None, now, first=True)).state if isinstance(event, ConditionMet) else None
    values = {"since": now, "watches": event.model_dump_json(), "state": state}
    new = insert(RoutineWatch).values(routine_id=routine_id, user_id=await require_user(session), **values)
    await session.execute(new.on_conflict_do_update(index_elements=[RoutineWatch.routine_id], set_=values))


def _watched(routine: RoutineView) -> bool:
    return routine.is_on and not routine.empty and isinstance(routine.schedule, WhenHappens)


async def _look(session: AsyncSession, routine: RoutineView, now: datetime, *, paused: bool) -> None:
    assert isinstance(routine.schedule, WhenHappens)  # noqa: S101 - `_watched`
    event = routine.schedule.event
    this = RoutineWatch.routine_id == routine.id
    query = select(RoutineWatch).where(this).execution_options(populate_existing=True)
    watch = (await session.execute(query)).scalar_one_or_none()
    if watch is None or paused:
        # A pause catches nothing up
        await _watch_from(session, routine.id, event, now)
        return
    if isinstance(event, ConditionMet):
        looked = await look(session, event, watch.state, now, first=False)
        await session.execute(update(RoutineWatch).where(this).values(state=looked.state))
        await _keep(session, routine.id, [looked.happened] if looked.happened else [])
        return
    await _keep(session, routine.id, await _found(session, event, watch.since, now))


async def _found(session: AsyncSession, event: StartsOn, since: datetime, now: datetime) -> list[Happened]:
    return await happened(session, event, max(since, now - LOOKS_BACK), now)


async def _keep(session: AsyncSession, routine_id: UUID, found: Sequence[Happened]) -> None:
    if not found:
        return
    shared = {"user_id": await require_user(session), "routine_id": routine_id}
    rows = [{"id": uuid.uuid7(), **shared, "key": each.key, "row": each.row.model_dump(mode="json")} for each in found]
    await session.execute(insert(RoutineEvent).values(rows).on_conflict_do_nothing())


def _waiting(routine_id: UUID):  # noqa: ANN202 - a condition of a query
    return (RoutineEvent.routine_id == routine_id) & RoutineEvent.run_id.is_(None)


async def _start(session: AsyncSession, row: Routine, routine_id: UUID) -> None:
    """Its wake is due, when something waits that came since its last run: one blocked isn't started over and over."""
    last = select(func.max(Run.started_at)).where(Run.routine == row.name, Run.trigger == "wake").scalar_subquery()
    query = select(RoutineEvent.id).where(_waiting(routine_id), or_(last.is_(None), RoutineEvent.created_at > last))
    if (await session.execute(query.limit(1))).first() is None:
        return
    new = insert(Wake).values(
        id=uuid.uuid7(), user_id=await require_user(session), kind="routine", routine_id=row.id, due_at=func.now()
    )
    # One that waits to try again after a failure takes these too, now
    due = {"due_at": func.now()}
    await session.execute(
        new.on_conflict_do_update(
            index_elements=[Wake.routine_id], set_=due, where=Wake.run_id.is_(None) & (Wake.due_at > func.now())
        )
    )


async def take_events(session: AsyncSession, routine: RoutineView, run_id: UUID, now: datetime) -> list[str]:
    """
    What started this run, from now on its own: all that wait, and those of a run that failed. Their keys.

    Each try of a routine that isn't on yet takes the last one there was, one that an earlier try took too, so that you
    see what it would give.
    """
    if not isinstance(routine.schedule, WhenHappens):
        return []
    event = routine.schedule.event
    last: list[Happened] = []
    if not routine.is_on:
        last = (await _found(session, event, now - LOOKS_BACK, now))[-1:]
        await _keep(session, routine.id, last)
    failed = select(Run.id).where(
        Run.routine == routine_of(routine.id), or_(Run.result == "failed", Run.status == "interrupted")
    )
    free = or_(
        RoutineEvent.run_id.is_(None),
        RoutineEvent.run_id.in_(failed),
        RoutineEvent.key.in_([each.key for each in last]),
    )
    taken = (
        update(RoutineEvent)
        .where(RoutineEvent.routine_id == routine.id, free)
        .values(run_id=run_id)
        .returning(RoutineEvent.key)
    )
    return list((await session.execute(taken)).scalars())
