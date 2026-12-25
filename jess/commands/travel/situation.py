"""
What there is to do about travel, from the database alone: which trips are to be worked out again, and which go.

Each way there or back keeps a digest of all it came from, so nothing is asked of Google Maps to know it still holds.
"""

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.places.maps_key import maps_key_id
from jess.commands.series.engine import NoTimeZoneError, home_zone
from jess.commands.settings import read_settings
from jess.commands.travel.between import Around, Between, Key, betweens_of
from jess.commands.travel.rows import TripRow, WriteTravel, read_rows
from jess.commands.travel.rules import TravelMode, read_travel_rules
from jess.commands.travel.stops import read_stops
from jess.commands.travel.times import PASSING
from jess.db.connection_models import Connection
from jess.db.models import Change, ChangeSet
from shared.sign_in_contract import Permission

# How far ahead travel is written
AHEAD = timedelta(days=35)


@dataclass(frozen=True)
class ToWrite:
    """The ways of a between that aren't written as it is now."""

    between: Between
    digest: str
    keys: tuple[Key, ...]


@dataclass(frozen=True)
class Situation:
    rows: dict[Key, TripRow]
    asked: dict[Key, TravelMode]
    home: str | None
    to_write: tuple[ToWrite, ...] = ()
    gone: tuple[TripRow, ...] = ()

    @property
    def digest(self) -> str:
        """The same while there is the same to do."""
        said = [(each.digest, each.keys) for each in self.to_write], [str(each.id) for each in self.gone]
        return hashlib.sha256(repr(said).encode()).hexdigest()


async def read_around(session: AsyncSession) -> Around:
    key = await maps_key_id(session)
    home = (await read_settings(session)).home_place
    return Around(home, await read_travel_rules(session), str(key) if key else None)


async def read_situation(session: AsyncSession, now: datetime) -> Situation:
    around = await read_around(session)
    try:
        zone = await home_zone(session)
    except NoTimeZoneError:
        # Without a day of yours there is nothing to say of one
        return Situation({}, {}, around.home)
    today = now.astimezone(zone).replace(hour=0, minute=0, second=0, microsecond=0)
    betweens = betweens_of(await read_stops(session, today, today + AHEAD), zone)
    rows = await read_rows(session, today.astimezone(UTC), [anchor for each in betweens for anchor, _ in each.keys])
    asked = {key: row.asked_mode for key, row in rows.items() if row.asked_mode}
    undone = await _undone(session, now)
    to_write, expected = [], set[Key]()
    for each in betweens:
        digest = around.digest(each, asked)
        keys = tuple(key for key in each.keys if _is_stale(key, rows.get(key), digest, undone))
        if not each.is_over(now):
            expected.update(each.keys)
            to_write += [ToWrite(each, digest, keys)] if keys else []
        else:
            expected.update(key for key in each.keys if key not in keys)
    connected = await _writable(session)
    gone = tuple(
        row
        for key, row in rows.items()
        if key not in expected
        and row.at > now
        and not row.yours
        and (row.id, None) not in undone.rows
        # Nothing of an account Jess can't write is forgotten: its events are still there
        and (row.account_id is None or row.account_id in connected)
    )
    return Situation(rows, asked, around.home, tuple(to_write), gone)


@dataclass(frozen=True)
class _Undone:
    """What Jess wrote and you undid, which it doesn't do again: by row, or by key for a way that is no longer there."""

    rows: frozenset[tuple[Any, str | None]]
    keys: frozenset[tuple[Key, str]]


def _is_stale(key: Key, row: TripRow | None, digest: str, undone: _Undone) -> bool:
    if row is None:
        return (key, digest) not in undone.keys
    if row.yours or (row.id, digest) in undone.rows:
        return False
    return row.made_from != digest or row.why in PASSING


async def _undone(session: AsyncSession, now: datetime) -> _Undone:
    undo = aliased(ChangeSet)
    query = (
        select(Change.row_id, Change.before, Change.after)
        .join(ChangeSet, ChangeSet.id == Change.change_set_id)
        .join(undo, undo.undoes == ChangeSet.id)
        .where(ChangeSet.command == WriteTravel.command, Change.table_name == "travel_blocks")
        .where(ChangeSet.created_at > now - AHEAD)
    )
    rows, keys = set[tuple[Any, str | None]](), set[tuple[Key, str]]()
    for row_id, before, after in await session.execute(query):
        if after is None:
            rows.add((row_id, None))
        elif before is None:
            keys.add((_key_of(after), after["made_from"]))
        elif "made_from" in after:
            rows.add((row_id, after["made_from"]))
    return _Undone(frozenset(rows), frozenset(keys))


def _key_of(values: Mapping[str, Any]) -> Key:
    row = TripRow.model_validate({name: values[name] for name in TripRow.model_fields})
    return row.key


async def _writable(session: AsyncSession) -> set[str]:
    query = select(Connection.account_id).where(Connection.granted.contains([Permission.OWN_EVENTS_WRITE.value]))
    return {each for each in (await session.execute(query)).scalars() if each}
