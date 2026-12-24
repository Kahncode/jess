"""A connected account whose events a test sets, synced at a time of its own."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from jess.commands import Actor, execute
from jess.commands.calendars.busy import BusyRefused, BusyTime, busy_time
from jess.commands.calendars.syncing import UnreadCalendar, sync_accounts
from jess.commands.settings import ChangeSettings
from jess.db.database import Database
from jess.providers.events import Period
from tests.connected_jess import ConnectedJess
from tests.fake_calendar import ME

NOW = datetime(2026, 12, 24, 10, tzinfo=UTC)
FAMILY = "family0123456789@group.calendar.google.com"
HOLIDAYS = "en.be#holiday@group.v.calendar.google.com"
SAM = "sam@example.org"
CALENDARS = [ME, FAMILY, HOLIDAYS, SAM]


@dataclass
class Copy:
    jess: ConnectedJess
    database: Database
    user: UUID
    account: UUID

    @classmethod
    async def connect(cls, jess: ConnectedJess, database: Database, user: UUID) -> Copy:
        connection_id = await jess.add()
        await jess.sign_in(connection_id, "1001")
        async with database.transaction(user_id=user) as session:
            await execute(session, ChangeSettings(home_time_zone="Europe/Brussels"), actor=Actor.YOU)
        return cls(jess, database, user, UUID(connection_id))

    async def sync(self, now: datetime = NOW, *accounts: UUID) -> list[UnreadCalendar]:
        async with self.database.transaction(user_id=self.user) as session:
            return await sync_accounts(session, self.jess.secrets, accounts or [self.account], now)

    async def busy(self, starts_at: datetime, ends_at: datetime, now: datetime = NOW) -> BusyTime | BusyRefused:
        async with self.database.transaction(user_id=self.user) as session:
            return await busy_time(session, self.jess.secrets, Period(starts_at=starts_at, ends_at=ends_at), now)

    async def period(self, starts_at: datetime = NOW, days: int = 90) -> dict[str, Any]:
        asked = {"starts_at": starts_at.isoformat(), "ends_at": (starts_at + timedelta(days=days)).isoformat()}
        answer = await self.jess.api.get("/api/calendar/events", params=asked)
        assert answer.status_code == 200, answer.text
        return answer.json()

    async def titles(self, starts_at: datetime = NOW) -> list[str]:
        return [each["title"] for each in (await self.period(starts_at))["events"]]
