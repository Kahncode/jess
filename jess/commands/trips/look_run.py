"""
The run that reads your travel events for trips (tech §1.3, §3.10): one typed call, tainted, with no tool and no grant.

An event's words may be anyone's, as an invitation's are. So whatever they say, all the run can do is raise a card, or
close one of its own that isn't so any more: a trip, and the time zone that follows it, comes only of your yes.
"""

from collections.abc import Collection, Mapping, Sequence
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.assistant import assistant_name
from jess.commands.costs.ledger import Purpose
from jess.commands.decisions.beside import FoundIn
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.injection.checked import Verdict
from jess.commands.layer import Actor, CommandError, execute
from jess.commands.models.roles import Role
from jess.commands.runs.agents import agent_job
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.series import clock
from jess.commands.trips.cards import (
    CloseFoundTrips,
    FoundTrip,
    TripTimes,
    changed_card,
    close_found,
    days_words,
    found_card,
    matter_of,
    open_found,
    was_closed_by_code,
)
from jess.commands.trips.commands import TripView, list_trips
from jess.commands.trips.finding import SaidTrip, SaidTrips, Travel, parts_of, problem, travels
from jess.commands.trips.projects import project_for
from jess.commands.trips.travels import Away, Part, away, has_a_night, same_clock
from jess.commands.zones import home_zone
from jess.db.trip_models import TripLook
from jess.db.user import require_user
from jess.settings import get_settings

if TYPE_CHECKING:
    from pydantic_ai.models import Model

NAME = "trips.look"
_COMMANDS = frozenset({RaiseDecision.command, CloseFoundTrips.command})


@agent_job(name="trips.look_run")
async def look_for_trips(held: HeldRun) -> Outcome:
    from jess.ai.failures import InvalidOutputError, RequestRefusedError  # noqa: PLC0415 - `jess.ai` uses the commands

    held.routine = NAME
    now = clock.now()
    async with held.record.transaction() as session:
        home = await home_zone(session)
        found = dict(enumerate(await travels(session, home, now)))
    try:
        said, verdicts = await _ask(held, home, found, now)
    except InvalidOutputError, RequestRefusedError:
        await _looked(held, list(found.values()))
        return Outcome(result=RunResult.FAILED, output="I couldn't tell whether your events make a trip")
    except CommandError as error:
        return Outcome(result=RunResult.FAILED, output=str(error))
    asked = 0
    async with held.work(_COMMANDS).transaction() as session:
        for each in said.trips:
            asked += await _propose(session, each, found, home, now)
    # One that couldn't be checked for orders is read again
    await _looked(held, [found[at] for at, verdict in enumerate(verdicts) if verdict is not Verdict.UNCHECKED])
    return Outcome(result=RunResult.DELIVER if asked else RunResult.SILENT, output=f"Trips to ask about: {asked}")


async def _ask(
    held: HeldRun, home: ZoneInfo, found: Mapping[int, Travel], now: datetime
) -> tuple[SaidTrips, list[Verdict]]:
    from jess.agents.prompts import prompt  # noqa: PLC0415 - as above
    from jess.ai.client import ModelCalls  # noqa: PLC0415
    from jess.outside.reader import Material, read_several  # noqa: PLC0415
    from jess.tools.loaded import Loaded, record_sources  # noqa: PLC0415 - tools use the commands

    async with held.record.transaction() as session:
        name = await assistant_name(session, get_settings().data.root)
        user_id = await require_user(session)
        await record_sources(
            session, held.id, Loaded(events={each.event.id for each in found.values()}, untrusted=True)
        )
    purpose = Purpose(Role.CLASSIFIER, routine=NAME, run_id=held.id)
    model: Model = await ModelCalls(held.record.database, held.client).model(user_id, purpose)
    materials = [
        Material(
            FoundIn(place="event", id=each.event.id, name=each.event.title, who=each.event.author),
            _label(each, home),
            each.words,
        )
        for each in found.values()
    ]
    said, verdicts = await read_several(
        held,
        model,
        prompt("find-trips", name),
        materials,
        SaidTrips,
        beside=f"Today is {now.astimezone(home):%A %Y-%m-%d}. Home is in the time zone {home.key}.",
        problem=lambda answer, numbers: problem(answer, numbers, found, home),
    )
    return said or SaidTrips(trips=[]), verdicts


def _label(travel: Travel, home: ZoneInfo) -> str:
    first, last = travel.days(home)
    event = travel.event
    if event.starts_at is None or event.ends_at is None:
        return f"An event on whole days, from {first} to {last}"
    starts_at, ends_at = event.starts_at.astimezone(home), event.ends_at.astimezone(home)
    return f"An event from {first} {starts_at:%H:%M} to {last} {ends_at:%H:%M}, on home's clock"


async def _looked(held: HeldRun, read: Sequence[Travel]) -> None:
    now = clock.now()
    async with held.work().transaction() as session:
        user_id = await require_user(session)
        for each in read:
            new = insert(TripLook).values(event_id=each.event.id, user_id=user_id, digest=each.digest, looked_at=now)
            same = {"digest": each.digest, "looked_at": now}
            await session.execute(new.on_conflict_do_update(index_elements=["event_id"], set_=same))


async def _propose(
    session: AsyncSession, said: SaidTrip, found: Mapping[int, Travel], home: ZoneInfo, now: datetime
) -> bool:
    """Whether it raised a card for it, or brought up to date the one there is."""
    parts, there = parts_of(said, found), ZoneInfo(said.time_zone)
    when = away(parts)
    if when is None or not has_a_night(when, there):
        return False
    travel = [found[each.number] for each in said.events]
    if (trip := _yours(await list_trips(session), travel, when, there, now)) is not None:
        to = TripTimes(trip_id=trip.id, **dict(when), events=parts)
        new = {each.event.id for each in travel if each.trip_id != trip.id}
        return not _is_during(trip, to, new) and await _propose_change(session, trip, to, home, now)
    first = next(each for each in travel if each.event.id == parts[0].event_id)
    project = await project_for(session, said.place)
    trip_found = FoundTrip(
        place=said.place,
        time_zone=said.time_zone,
        starts_at=when.starts_at,
        ends_at=when.ends_at,
        base_address=_base(said, found),
        space_id=first.space_id,
        project_id=project[0] if project else None,
        untrusted=any(each.event.untrusted for each in travel),
        events=parts,
    )
    matter = matter_of(parts[0].event_id)
    await _close_stale(session, {each.event_id for each in parts}, matter)
    card = found_card(trip_found, home, project[1] if project else None, now)
    card = card.model_copy(update={"again": await was_closed_by_code(session, matter)})
    return (await execute(session, card, actor=Actor.JESS)).value is not None


def _yours(
    trips: Sequence[TripView], travel: Sequence[Travel], when: Away, there: ZoneInfo, now: datetime
) -> TripView | None:
    """The trip of yours it is: one with an event of it, or there at the same time."""
    ids = {each.trip_id for each in travel}
    return next(
        (
            each
            for each in trips
            if each.id in ids
            or (
                each.starts_at < when.ends_at
                and (each.ends_at is None or when.starts_at < each.ends_at)
                and same_clock(ZoneInfo(each.time_zone), there, now)
            )
        ),
        None,
    )


def _is_during(trip: TripView, to: TripTimes, new: Collection[UUID]) -> bool:
    """Whether it changes nothing of when you are away, as a hotel for one of its nights. A new way there or back does."""
    if to.ends_at is None or trip.ends_at is None or to.starts_at < trip.starts_at or to.ends_at > trip.ends_at:
        return False
    ways = {each.part for each in to.events or () if each.event_id in new}
    leaves_later = Part.GOES in ways and to.starts_at != trip.starts_at
    return not leaves_later and not (Part.RETURNS in ways and to.ends_at != trip.ends_at)


async def _propose_change(session: AsyncSession, trip: TripView, to: TripTimes, home: ZoneInfo, now: datetime) -> bool:
    """A trip you said yes to changes only on another yes: what makes it so may be someone else's invitation."""
    if to.ends_at is None or to.events is None or (to.starts_at, to.ends_at) == (trip.starts_at, trip.ends_at):
        return False
    days = days_words(Away(starts_at=to.starts_at, ends_at=to.ends_at), to.events, home, ZoneInfo(trip.time_zone))
    return (await execute(session, changed_card(trip, to, days, now), actor=Actor.JESS)).value is not None


def _base(said: SaidTrip, found: Mapping[int, Travel]) -> str | None:
    """Where the stay's own event says it is, never the model's words."""
    stays = [found[each.number].event.place for each in said.events if each.part is Part.STAYS]
    return next((base for each in stays if (base := " ".join(each.split())[:500].strip())), None)


async def _close_stale(session: AsyncSession, events: set[UUID], matter: str) -> None:
    """One card for a trip: one raised for some of the same events, under another first event, goes."""
    stale = [
        row.id
        for row, trip in await open_found(session)
        if row.matter_key != matter and events & {each.event_id for each in trip.events}
    ]
    await close_found(session, stale)
