"""Travel in a calendar of yours, and "Finding your trips" run at the desk's time. Home is in Paris."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, LiteralString
from zoneinfo import ZoneInfo

import pytest

from jess.commands.calendars.syncing import sync_accounts
from jess.commands.series import clock
from jess.commands.settings import ChangeSettings
from jess.commands.trips.routine import ROUTINE
from jess.commands.zones import current_zone
from tests.fake_calendar import ME, event
from tests.fake_openrouter import Reply, calls
from tests.items import run
from tests.mail_sorting_desk import SortingMail

PARIS, LISBON = ZoneInfo("Europe/Paris"), ZoneInfo("Europe/Lisbon")
# That an event was read for trips, which a run notes
READ_FOR_TRIPS: tuple[LiteralString, ...] = (
    (
        "INSERT INTO trip_looks (event_id, user_id, digest, looked_at)"
        " SELECT id, user_id, repeat('0', 64), now() FROM calendar_events LIMIT 1"
    ),
    "INSERT INTO trip_asks (trip_id, user_id, run_id) SELECT t.id, t.user_id, r.id FROM trips t, runs r LIMIT 1",
)


def trip(place: str, zone: str, days: tuple[date, date], *parts: str) -> Reply:
    """What the model says: one trip, of the events it was given, in order."""
    events = [{"number": number, "part": part} for number, part in enumerate(parts)]
    first, last = (each.isoformat() for each in days)
    said = {"place": place, "time_zone": zone, "first_day": first, "last_day": last, "events": events}
    return calls("final_result", trips=[said])


@dataclass
class TripsDesk:
    mail: SortingMail

    async def start(self, monkeypatch: pytest.MonkeyPatch) -> TripsDesk:
        monkeypatch.setattr(clock, "now", lambda: self.mail.now)
        async with self.mail.session() as session:
            await run(session, ChangeSettings(home_time_zone=PARIS.key))
        return self

    def day(self, after: int) -> date:
        return self.mail.now.date() + timedelta(days=after)

    def at(self, after: int, hour: int, zone: ZoneInfo = PARIS) -> datetime:
        return datetime.combine(self.day(after), datetime.min.time(), zone).replace(hour=hour)

    async def put(self, name: str, starts: datetime | date, ends: datetime | date, **more: Any) -> None:  # noqa: ANN401
        """In your calendar, and in Jess's copy of it. Again: it moved."""
        again = {"etag": f'"{name}-{starts.isoformat()}-{ends.isoformat()}"'}
        self.mail.jess.google.events.put(ME, event(name, starts.isoformat(), ends.isoformat(), **again | more))
        await self.sync()

    async def sync(self) -> None:
        async with self.mail.session() as session:
            await sync_accounts(session, self.mail.jess.secrets, [self.mail.account], self.mail.now)

    async def look(self, *answers: Reply) -> None:
        """The routine, with what the model says each time it is asked."""
        # Whether what was put for whole days is time off is asked apart, after the sync: not here
        self.mail.models.answers = [calls("final_result", time_off=False)]
        await self.mail.work()
        self.mail.models.answers = list(answers)
        async with self.mail.session() as session:
            await ROUTINE.script(session)
        await self.mail.work()
        assert self.mail.models.answers == []

    async def trips(self) -> list[dict[str, Any]]:
        query = "SELECT place, time_zone, home_time, starts_at, ends_at, base_address FROM trips ORDER BY starts_at"
        return [dict(each) for each in (await self.mail.run(query)).mappings()]

    async def zone(self, at: datetime) -> str:
        """Yours at a moment."""
        async with self.mail.session() as session:
            zone = await current_zone(session)
        return f"{at.astimezone(zone):%H:%M}"
