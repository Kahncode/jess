"""
The tools on trips (features §7b): a chat reads them, and proposes one, a change or a removal with a card.

A trip moves the user's own hours, their routines and their reminders, so no run ever writes one (D93).
"""

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.raising import RaiseApproval
from jess.commands.proposals.trips import (
    NewTrip,
    TripChange,
    TripToRemove,
    propose_new_trip,
    propose_no_trip,
    propose_trip_change,
)
from jess.commands.trips.commands import TripView, list_trips
from jess.db.time_models import Run
from jess.outside.sources import Whose, declare
from jess.tools.asking import Asked, NoArguments, asked
from jess.tools.registry import CHATS, Call, Result, tool


class TripsFound(BaseModel):
    trips: list[TripView]


declare(TripView, Whose.ROW, "time_zone")


async def _tainted(session: AsyncSession, call: Call) -> bool:
    """Whether the run read someone else's words, which a trip it asks for may then hold."""
    return (await session.execute(select(Run.tainted).where(Run.id == call.held.id))).scalar_one()


@tool(
    "trips_read",
    "The user's trips: where, from when to when, in which time zone, where they stay, and the project of each.",
    NoArguments,
    answers=TripsFound,
)
async def read_trips(call: Call, _: NoArguments) -> Result:
    async with call.transaction() as session:
        trips = await list_trips(session)
    return Result(f"Read {len(trips)} trips", TripsFound(trips=trips))


@tool(
    "trips_propose_add",
    "Ask the user, with a card, to add a trip: at least one night away, in their own time zone too. Their windows,"
    " routines and reminders are then in the time zone there. Nothing changes until they tap yes.",
    NewTrip,
    given_to=CHATS,
    answers=Asked,
    commands=(RaiseApproval,),
)
async def add_trip(call: Call, new: NewTrip) -> Result:
    async with call.transaction() as session:
        return asked(await propose_new_trip(session, new, untrusted=await _tainted(session, call)))


@tool(
    "trips_propose_change",
    "Ask the user, with a card, to change a trip: its days, its place, where they stay, or to keep home's time there."
    " Nothing changes until they tap yes.",
    TripChange,
    given_to=CHATS,
    answers=Asked,
    commands=(RaiseApproval,),
)
async def change_trip(call: Call, change: TripChange) -> Result:
    async with call.transaction() as session:
        return asked(await propose_trip_change(session, change, untrusted=await _tainted(session, call)))


@tool(
    "trips_propose_remove",
    "Ask the user, with a card, to remove a trip, as when it is off. Nothing changes until they tap yes.",
    TripToRemove,
    given_to=CHATS,
    answers=Asked,
    commands=(RaiseApproval,),
)
async def remove_trip(call: Call, trip: TripToRemove) -> Result:
    async with call.transaction() as session:
        return asked(await propose_no_trip(session, trip))
