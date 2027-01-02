"""
Which tasks can only be done at home, for each trip that comes within four weeks: by where they are, then by what they are.

A worker's pass (`look_ahead`) looks for what wasn't judged yet. Those with a place are code's: a job asks Google Maps
whether it is in your city, and keeps the answer alone, never where it is (D103). The others are read in one typed call
for the trip (`wait_run`). Without a key for Google Maps, or a home, that call reads those with a place too.
"""

from collections.abc import Sequence
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import ColumnElement, Select, Text, and_, exists, or_, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.costs.ledger import Purpose, limit_reached
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.items.common import OPEN_STATUSES, Owner, Preset, subtree
from jess.commands.layer import Actor, execute
from jess.commands.models.roles import Role, model_for
from jess.commands.places.maps_key import maps_key_id
from jess.commands.runs.leases import NewRun, RunKind
from jess.commands.runs.registry import RunResult
from jess.commands.secrets.client import SecretsClient
from jess.commands.series import clock
from jess.commands.settings import read_settings
from jess.commands.travel.choosing import kilometers
from jess.commands.travel.rules import read_travel_rules
from jess.commands.travel.stops import places_of
from jess.commands.travel.times import PASSING, Unknown
from jess.commands.travel.writing import KNOWN, Known, ways_of
from jess.commands.trips.waiting import HoldTasks, Judged, is_outdated, waits_card
from jess.db.item_models import Item
from jess.db.models import Change, ChangeSet
from jess.db.time_models import Run
from jess.db.trip_models import Trip, TripAsk, TripItem
from jess.db.user import require_user
from jess.jobs import defer, defer_at, job
from jess.providers.places import Position
from jess.settings import get_settings

JOB = "trips.place_tasks"
# As far as a plan ever goes: what is added until then is judged too
AHEAD = timedelta(weeks=4)
_TRY_AGAIN = timedelta(minutes=30)
_MOST_TRIES = 3
_QUEUED = text("SELECT EXISTS (SELECT 1 FROM procrastinate_jobs WHERE task_name = :task AND status = 'todo')")


async def _trips(session: AsyncSession, now: datetime) -> Sequence[Trip]:
    coming = Trip.starts_at < now + AHEAD, or_(Trip.ends_at.is_(None), Trip.ends_at > now)
    return (await session.execute(select(Trip).where(*coming).order_by(Trip.starts_at, Trip.id))).scalars().all()


def _tasks_for(trip: Trip) -> Select[Item]:
    """Your open tasks, but for those of the trip's project, and those whose judging you undid."""
    under, undo = aliased(Item), aliased(ChangeSet)
    undone = (
        select(Change.after["item_id"].astext)
        .join(ChangeSet, ChangeSet.id == Change.change_set_id)
        .join(undo, undo.undoes == ChangeSet.id)
        .where(ChangeSet.command == HoldTasks.command, Change.table_name == TripItem.__tablename__)
        .where(Change.before.is_(None), Change.after["trip_id"].astext == str(trip.id))
    )
    query = select(Item).where(Item.status.in_(OPEN_STATUSES), Item.owner.in_((Owner.YOU, Owner.TOGETHER)))
    query = query.where(Item.preset.not_in((Preset.PROJECT, Preset.GOAL)), ~exists().where(under.parent_id == Item.id))
    query = query.where(Item.id.not_in(subtree(trip.project_id)), Item.id.cast(Text).not_in(undone))
    return query.order_by(Item.due.nulls_last(), Item.id)


def _judged(trip: Trip, *which: ColumnElement[bool]) -> ColumnElement[bool]:
    return exists().where(and_(TripItem.trip_id == trip.id, TripItem.item_id == Item.id, *which))


def _to_place(trip: Trip) -> Select[Item]:
    """With a place nobody looked at for this trip, unless you said yourself whether it waits."""
    known = _judged(trip, or_(TripItem.yours, TripItem.place_id == Item.place_id))
    return _tasks_for(trip).where(Item.place_id.is_not(None), ~known)


async def knows_places(session: AsyncSession) -> bool:
    return (await read_settings(session)).home_place is not None and await maps_key_id(session) is not None


async def to_read(session: AsyncSession, trip: Trip, most: int) -> list[Item]:
    """Those the typed call reads, the ones due first before the others."""
    query = _tasks_for(trip).where(~_judged(trip)).limit(most)
    if await knows_places(session):
        query = query.where(Item.place_id.is_(None))
    return list((await session.execute(query)).scalars())


async def look_ahead(session: AsyncSession) -> None:
    """The worker's pass: queue what there is to judge."""
    if not (trips := await _trips(session, clock.now())):
        return
    if await knows_places(session) and not (await session.execute(_QUEUED, {"task": JOB})).scalar_one():
        for trip in trips:
            if (await session.execute(_to_place(trip).limit(1))).first():
                await defer(session, place_tasks)
                break
    for trip in trips:
        await _read_others(session, trip)


@job(name=JOB)
async def place_tasks(session: AsyncSession) -> None:
    client = SecretsClient(get_settings().secrets)
    try:
        await judge_places(session, client, KNOWN, clock.now())
    finally:
        await client.close()


async def judge_places(session: AsyncSession, client: SecretsClient, known: Known, now: datetime) -> None:
    """Whether each place is in your city. One nobody finds counts as there: the card says so, and you may untick it."""
    ways = ways_of(session, client, known, (await read_settings(session)).home_place, now)
    radius, passing = (await read_travel_rules(session)).city_radius_km, False
    for trip in await _trips(session, now):
        items = (await session.execute(_to_place(trip))).scalars().all()
        places, judged = await places_of(session, [each.id for each in items]), []
        home = await ways.at_home() if items else None
        for item in items:
            there = await ways.position(places[item.id])
            if isinstance(home, Unknown) or (isinstance(there, Unknown) and there.why in PASSING):
                passing = True
                continue
            near = not isinstance(there, Position) or home is None or kilometers(home, there) <= radius
            judged.append(Judged(item_id=item.id, waits=near, place_id=item.place_id))
        if judged:
            await hold(session, trip.id, judged)
    if passing:
        await defer_at(session, now + _TRY_AGAIN, place_tasks)


async def hold(session: AsyncSession, trip_id: UUID, judged: Sequence[Judged]) -> int:
    """And ask, when more wait, or others than the open card says. How many wait now that didn't."""
    new = (await execute(session, HoldTasks(trip_id=trip_id, judged=tuple(judged)), actor=Actor.JESS)).value
    card = await waits_card(session, trip_id)
    if card is not None and (new or await is_outdated(session, card)):
        await execute(session, card, actor=Actor.JESS)
    return new


HOLDS = frozenset({HoldTasks.command, RaiseDecision.command})


async def _read_others(session: AsyncSession, trip: Trip) -> None:
    """One call for the trip, tried again when it failed."""
    from jess.commands.runs.agents import queue_run  # noqa: PLC0415 - it uses the secrets' client
    from jess.commands.trips.wait_run import read_waiting  # noqa: PLC0415 - it reads what is here

    query = select(TripAsk.tries, Run.status, Run.result).join(Run, Run.id == TripAsk.run_id)
    asked = (await session.execute(query.where(TripAsk.trip_id == trip.id))).first()
    if asked is not None:
        failed = asked.status == "interrupted" or asked.result == RunResult.FAILED
        if not failed or asked.tries >= _MOST_TRIES:
            return
    if await model_for(session, Role.CLASSIFIER) is None or not await to_read(session, trip, 1):
        return
    if await limit_reached(session, Purpose(Role.CLASSIFIER)) is not None:
        return
    # Titles may be someone else's words: it reads them with no tools (tech §1.3)
    new = NewRun(RunKind.MODEL, "background", tainted=True, state={"trip": str(trip.id)})
    run_id, tries = await queue_run(session, read_waiting, new), asked.tries + 1 if asked else 1
    values = {"trip_id": trip.id, "user_id": await require_user(session), "run_id": run_id, "tries": tries}
    again = {"run_id": run_id, "tries": tries}
    adding = insert(TripAsk).values(**values).on_conflict_do_update(index_elements=["trip_id"], set_=again)
    await session.execute(adding)
