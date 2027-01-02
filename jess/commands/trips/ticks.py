"""One task on a trip's page (features §7b): you say whether it waits until you are home, as on the card."""

from typing import Self
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, Command, Done, NotFoundError, execute
from jess.commands.trips.commands import get_trip
from jess.commands.trips.waiting import HoldTasks, keep_off
from jess.db.models import Item
from jess.db.trip_models import TripItem


class NotOfTheTripError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such task among those of the trip")


class SetWait(Command[None]):
    """Left to wait, it loses its times during the trip; otherwise it is planned there. Jess never judges it again."""

    command = "trips.set_wait"
    only_yours = True
    trip_id: UUID
    item_id: UUID
    waits: bool

    async def apply(self, session: AsyncSession) -> Done[None]:
        from jess.commands.planning.arriving import note_new  # noqa: PLC0415 - planning reads the trips

        trip, row = await get_trip(session, self.trip_id, lock=True), TripItem
        said = update(row).where(row.trip_id == trip.id, row.item_id == self.item_id)
        found = await session.execute(said.values(waits=self.waits, yours=True).returning(row.id))
        if found.first() is None:
            raise NotOfTheTripError
        title = (await session.get_one(Item, self.item_id)).title
        if self.waits:
            await keep_off(session, trip, [self.item_id])
            return Done(f'"{title}" waits until you\'re back from {trip.place}', None)
        await note_new(session, self.item_id)
        return Done(f'"{title}" no longer waits until you\'re back from {trip.place}', None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        hold = await HoldTasks.example(session)
        await execute(session, hold, actor=Actor.JESS)
        return cls(trip_id=hold.trip_id, item_id=hold.judged[0].item_id, waits=False)
