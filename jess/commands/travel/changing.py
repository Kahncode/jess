"""One trip by another mode (features §7): worked out again, and kept so through every replan, until you say otherwise."""

from dataclasses import dataclass
from datetime import datetime
from typing import Self
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.calendars.writing import hold_syncs
from jess.commands.layer import Actor, Command, CommandError, Done, Executed, NotFoundError
from jess.commands.secrets.client import SecretsClient
from jess.commands.series.engine import home_zone
from jess.commands.settings import read_settings
from jess.commands.travel.between import Between, Key, Way, betweens_of
from jess.commands.travel.rows import TripRow, example_row, read_rows, save_example, save_rows
from jess.commands.travel.rules import TravelMode
from jess.commands.travel.situation import AHEAD, Situation, ToWrite, read_around
from jess.commands.travel.stops import Stop, read_stops
from jess.commands.travel.writing import TITLES, Known, changes_for, ways_of, write_changes
from jess.db.connection_models import Connection
from jess.db.planning_models import TravelBlock


class TripNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such trip")


class TripOverError(CommandError):
    code = "trip_over"

    def __init__(self) -> None:
        super().__init__("This trip is over, or what it was for has changed")


class ChangeTripMode(Command[None]):
    """The trip by the mode you ask for, None for the one of your rules, with what that changes of the trip before."""

    command = "travel.change_mode"
    mode: TravelMode | None
    rows: tuple[TripRow, ...]

    async def apply(self, session: AsyncSession) -> Done[None]:
        await save_rows(session, self.rows)
        return Done(f"Changed a trip: {TITLES[self.mode].lower() if self.mode else 'by your rules again'}", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        row = example_row()
        await save_example(session, row)
        changed = {"mode": TravelMode.TAXI, "asked_mode": TravelMode.TAXI, "reason": None}
        return cls(mode=TravelMode.TAXI, rows=(row.model_copy(update=changed),))


@dataclass(frozen=True)
class FoundTrip:
    """A trip to come, with what it goes between as your calendars are now."""

    key: Key
    between: Between
    rows: dict[Key, TripRow]
    home: str | None

    @property
    def way(self) -> Way:
        return self.key[1]

    @property
    def row(self) -> TripRow:
        return self.rows[self.key]

    @property
    def stop(self) -> Stop:
        """What it is for."""
        stop = self.between.after if self.way is Way.THERE else self.between.before
        assert stop is not None  # noqa: S101 - the between has the trip's key
        return stop

    @property
    def from_before(self) -> Stop | None:
        """The place it goes straight on from. None: home."""
        before = self.between.before if self.way is Way.THERE else None
        if before is None:
            return None
        ends = (before.place.address, before.place.place_id), (self.row.origin, self.row.origin_place_id)
        return before if ends[0] == ends[1] else None


async def find_trip(session: AsyncSession, trip_id: UUID, now: datetime) -> FoundTrip:
    """Its row is locked until the transaction ends."""
    query = select(TravelBlock.at).where(TravelBlock.id == trip_id).with_for_update()
    if (at := (await session.execute(query)).scalar_one_or_none()) is None:
        raise TripNotFoundError
    if at <= now:
        raise TripOverError
    zone = await home_zone(session)
    today = now.astimezone(zone).replace(hour=0, minute=0, second=0, microsecond=0)
    betweens = betweens_of(await read_stops(session, today, today + AHEAD), zone)
    rows = await read_rows(session, today, [anchor for each in betweens for anchor, _ in each.keys])
    key = next((key for key, row in rows.items() if row.id == trip_id), None)
    between = next((each for each in betweens if key in each.keys and not each.is_over(now)), None)
    if key is None or between is None:
        raise TripOverError
    return FoundTrip(key, between, rows, (await read_settings(session)).home_place)


async def change_mode(  # noqa: PLR0913 - the trip, its mode and what works it out
    session: AsyncSession,
    client: SecretsClient,
    known: Known,
    trip_id: UUID,
    mode: TravelMode | None,
    *,
    now: datetime,
) -> Executed[None]:
    """A trip you had moved or deleted is Jess's again, where this mode puts it."""
    accounts = select(Connection.account_id).where(Connection.account_id.is_not(None))
    await hold_syncs(session, [each for each in (await session.execute(accounts)).scalars() if each])
    found = await find_trip(session, trip_id, now)
    key, between, rows = found.key, found.between, found.rows
    asked = {each: row.asked_mode for each, row in rows.items() if row.asked_mode and each != key}
    asked |= {key: mode} if mode else {}
    around = await read_around(session)
    to_write = ToWrite(between, around.digest(between, asked), _of_jess(between, key, rows))
    ways = ways_of(session, client, known, around.home, now)
    changes = await changes_for(ways, Situation(rows, asked, around.home), to_write)

    def command(changed: tuple[TripRow, ...]) -> ChangeTripMode:
        return ChangeTripMode(mode=mode, rows=changed)

    return await write_changes(session, client, changes, command, actor=Actor.YOU, now=now)


def _of_jess(between: Between, key: Key, rows: dict[Key, TripRow]) -> tuple[Key, ...]:
    """The trip, and the one that goes with it unless you moved or deleted that one."""
    return tuple(each for each in between.keys if each == key or each not in rows or not rows[each].yours)
