"""Someone who goes places, on their bike: their events, tasks and travel at a fake Google whose home is at 50.85, 4.35."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text

from jess.commands.places.commands import NewPlace, SetPlace
from jess.commands.places.views import PlaceSource
from jess.commands.planning import trips
from jess.commands.settings import ChangeSettings
from jess.commands.travel.changing import change_mode
from jess.commands.travel.following import follow_travel
from jess.commands.travel.rules import TravelMode
from jess.commands.travel.writing import Known
from jess.db.database import Database
from jess.db.planning_models import TravelBlock
from jess.settings import JessSettings
from tests.fake_calendar import ME
from tests.fake_google.maps_api import HOME
from tests.planning_desk import PlanningDesk, planning_desk
from tests.test_places import _give_key

CLINIC, OFFICE = "Clinic Example, Rue Basse 5", "Office Example, Quai 9"
# By bike it takes 10 minutes, and 5 to park
BIKE = timedelta(minutes=15)
type Trip = tuple[str, datetime, datetime]


@dataclass
class Traveller:
    planning: PlanningDesk
    known: Known = field(default_factory=Known)

    @property
    def google(self) -> Any:  # noqa: ANN401
        return self.planning.desk.google

    @property
    def maps(self) -> Any:  # noqa: ANN401
        return self.planning.api.google.maps

    def meet(self, name: str, starts_at: datetime, place: str = CLINIC, minutes: int = 60, **more: Any) -> None:  # noqa: ANN401
        self.planning.busy(name, starts_at, starts_at + timedelta(minutes=minutes), location=place, **more)

    def edit(self, event_id: str, starts_at: datetime, minutes: int = 60) -> None:
        ends_at = starts_at + timedelta(minutes=minutes)
        times = {"start": {"dateTime": starts_at.isoformat()}, "end": {"dateTime": ends_at.isoformat()}}
        self.google.edit(ME, event_id, **times)

    async def sync(self) -> bool:
        """A sync, then the job it queued. Whether it queued one."""
        await self.planning.desk.copy.sync(self.planning.now)
        return await self.follow()

    async def follow(self) -> bool:
        async with self.planning.work.transaction() as session:
            queued = text(
                "DELETE FROM procrastinate_jobs WHERE task_name = 'travel.follow' AND scheduled_at IS NULL RETURNING id"
            )
            if not (await session.execute(queued)).all():
                return False
        await follow_travel(self.planning.work, self.planning.client, self.known, self.planning.now)
        return True

    def marked(self) -> dict[str, dict[str, Any]]:
        """What Jess wrote in the main calendar at Google, by event id."""
        kept = self.google.events.kept(ME)
        return {key: each for key, each in kept.items() if "extendedProperties" in each}

    def travel(self) -> list[Trip]:
        found = []
        for each in self.marked().values():
            starts_at, ends_at = (datetime.fromisoformat(each[end]["dateTime"]) for end in ("start", "end"))
            found.append((each["summary"], starts_at, ends_at))
        return sorted(found, key=lambda each: each[1])

    async def rows(self) -> list[TravelBlock]:
        return await self.planning.desk.rows(TravelBlock)

    async def why(self) -> set[tuple[str, str | None]]:
        return {(row.way, row.why) for row in await self.rows()}

    async def change(self, trip_id: UUID, mode: TravelMode | None) -> UUID:
        async with self.planning.work.transaction() as session:
            now = self.planning.now
            done = await change_mode(session, self.planning.client, self.known, trip_id, mode, now=now)
        assert done.change_set_id is not None
        return done.change_set_id

    async def place(self, title: str, latitude: float, *, of: str | None = None) -> None:
        """The task, `of` or the one of this title, is at a place Google Maps knows, found by the title."""
        ref = title.replace(" ", "-")
        self.put(ref, f"Shop of {title}", f"Quai {title} 7", latitude)
        place = NewPlace(source=PlaceSource.GOOGLE, address=title, source_ref=ref)
        await self.planning.run(SetPlace(item_id=self.planning.ids[of or title], place=place))

    def put(self, ref: str, name: str, street: str, latitude: float) -> None:
        location = {"latitude": latitude, "longitude": 4.35}
        self.maps.places.append({"id": ref, "name": name, "street": street, "kinds": [], "location": location})


@asynccontextmanager
async def traveller(
    settings: JessSettings, database: Database, user_id: UUID, folder: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Traveller]:
    async with planning_desk(settings, database, user_id, folder) as desk:
        you = Traveller(desk)
        # The plan shares what this process knows: here, what this test does
        monkeypatch.setattr(trips, "KNOWN", you.known)
        assert (await _give_key(desk.api)).status_code == 200
        await desk.run(ChangeSettings(home_place=HOME))
        for place_id, words, latitude in (("clinic", CLINIC, 50.87), ("office", OFFICE, 50.88)):
            name, street = words.split(", ")
            you.put(place_id, name, street, latitude)
        you.maps.routes.clock = lambda: desk.now
        you.maps.routes.lasts |= {"BICYCLE": 600, "WALK": 1800}
        yield you


def around(starts_at: datetime, minutes: int = 60) -> list[Trip]:
    ends_at = starts_at + timedelta(minutes=minutes)
    return [("Travel by bike", starts_at - BIKE, starts_at), ("Travel by bike", ends_at, ends_at + BIKE)]
