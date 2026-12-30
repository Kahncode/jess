"""The time engine as the worker runs it, at a test's time, with reminders on tasks."""

from datetime import UTC, datetime
from uuid import UUID

import pytest
from sqlalchemy import select

from jess.commands.items.create import example_item
from jess.commands.reminders.commands import KIND, AddReminder
from jess.commands.reminders.views import ReminderWhen
from jess.commands.runs.starting import Restart, claim_due_wakes
from jess.commands.series import clock
from jess.commands.settings import ChangeSettings
from jess.db.database import Database
from jess.db.models import Decision
from jess.settings import JessSettings, WorkerSettings
from jess.worker.main import run_worker
from tests.items import run

# Mon 02/01/2090, in Paris (UTC+1): far enough ahead that no wake is ever written in the past by the database's clock
MONDAY = datetime(2090, 1, 2, 11, tzinfo=UTC)
AT_1430 = datetime(2090, 1, 2, 13, 30, tzinfo=UTC)
UP = Restart.of(WorkerSettings(), up_since=datetime(2026, 1, 1, tzinfo=UTC))  # up for long: no catch-ups


class Clock:
    def __init__(self) -> None:
        self.at = MONDAY

    def __call__(self) -> datetime:
        return self.at


@pytest.fixture
def now(monkeypatch: pytest.MonkeyPatch) -> Clock:
    fixed = Clock()
    monkeypatch.setattr(clock, "now", fixed)
    return fixed


class Jess:
    """The time engine as the worker runs it, at the test's time."""

    def __init__(self, settings: JessSettings, database: Database, user_id: UUID, now: Clock) -> None:
        self.settings, self.database, self.user_id, self.now = settings, database, user_id, now

    async def runs_at(self, at: datetime) -> int:
        """Claim what is due at `at` and run its jobs. Return how many wakes it claimed."""
        self.now.at = at
        async with self.database.transaction(user_id=self.user_id) as session:
            claimed = await claim_due_wakes(session, at, UP)
        await run_worker(self.settings, wait=False, install_signal_handlers=False)
        return claimed

    async def cards(self) -> list[Decision]:
        async with self.database.transaction(user_id=self.user_id) as session:
            query = select(Decision).where(Decision.kind == KIND).order_by(Decision.created_at)
            return list((await session.execute(query)).scalars())


@pytest.fixture
async def jess(settings: JessSettings, database: Database, user_id: UUID, now: Clock) -> Jess:
    async with database.transaction(user_id=user_id) as session:
        await run(session, ChangeSettings(home_time_zone="Europe/Paris"))
    return Jess(settings, database, user_id, now)


async def remind(jess: Jess, title: str, when: ReminderWhen, **fields: object) -> UUID:
    async with jess.database.transaction(user_id=jess.user_id) as session:
        item_id = (await example_item(session, title, **fields)).id
        await run(session, AddReminder(item_id=item_id, when=when))
    return item_id
