"""A week a test plans, moves and undoes, with a fake Google beyond Jess's own code and the `secrets` service."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import text

from jess.commands import Command
from jess.commands.calendars.polling import poll_account
from jess.commands.calendars.settling import settle
from jess.commands.planning.following import follow_google
from jess.commands.planning.freeing import delete_events_of
from jess.commands.planning.keeping import keep_plan
from jess.commands.planning.replanning import plan
from jess.commands.planning.runs import PlanRunView, read_run
from jess.commands.planning.starting import start_replan
from jess.commands.scheduling.windows import AddWindow
from jess.commands.trips.commands import AddTrip
from jess.db.database import Database
from jess.db.models import PlannedBlock
from jess.jobs import Work
from jess.settings import JessSettings
from tests.calendar_copy import NOW
from tests.calendar_desk import Desk, calendar_desk
from tests.conftest import write_headers
from tests.fake_calendar import ME, event
from tests.fake_openrouter import FakeOpenRouter
from tests.items import item, run

BRUSSELS = ZoneInfo("Europe/Brussels")


def at(day: int, hour: int, minute: int = 0) -> datetime:
    """In December 2026, where you live. It is Thursday the 24th, 11:00."""
    return datetime(2026, 12, day, hour, minute, tzinfo=BRUSSELS)


def a_trip(starts_at: datetime, ends_at: datetime | None, **more: Any) -> AddTrip:  # noqa: ANN401
    """To Lisbon, in home's time, so that every hour of a test is home's."""
    given = {"place": "Lisbon", "time_zone": "Europe/Lisbon", "home_time": True}
    return AddTrip.model_validate(given | {"starts_at": starts_at, "ends_at": ends_at} | more)


@dataclass
class PlanningDesk:
    desk: Desk
    now: datetime = NOW
    ids: dict[str, UUID] = field(default_factory=dict)
    space: UUID | None = None

    @property
    def client(self) -> Any:  # noqa: ANN401
        return self.desk.copy.jess.secrets

    @property
    def api(self) -> Any:  # noqa: ANN401
        return self.desk.copy.jess

    @property
    def work(self) -> Work:
        return Work(self.desk.copy.database, self.desk.copy.user)

    async def task(self, title: str, minutes: int | None = 60, **fields: Any) -> UUID:  # noqa: ANN401
        async with self.work.transaction() as session:
            # That of the account, so its time off is theirs
            self.space = self.space or self.api.space
            self.ids[title] = (await item(session, title, estimate_min=minutes, **{"space_id": self.space} | fields)).id
        return self.ids[title]

    async def run[T](self, command: Command[T]) -> T:
        async with self.work.transaction() as session:
            return await run(session, command)

    def busy(self, name: str, starts_at: datetime, ends_at: datetime, **more: Any) -> None:  # noqa: ANN401
        self.desk.google.events.put(ME, event(name, starts_at.isoformat(), ends_at.isoformat(), **more))

    async def replan(self) -> PlanRunView:
        async with self.work.transaction() as session:
            started = await start_replan(session)
        return await self.carry_out(started.id)

    async def carry_out(self, run_id: UUID) -> PlanRunView:
        await plan(self.work, self.client, run_id, lambda: self.now)
        async with self.work.transaction() as session:
            ended = await read_run(session, run_id)
        assert ended is not None
        return ended

    async def keep(self, *, daily: bool = False, slipped: bool = False) -> bool:
        """The job between two replans, the daily check, or the end of the day's plan."""
        return await keep_plan(self.work, self.client, lambda: self.now, daily=daily, slipped=slipped)

    async def cards(self) -> list[dict[str, Any]]:
        """The Inbox's cards about the plan."""
        inbox = (await self.api.api.get("/api/decisions")).json()
        every = [*inbox["today"], *inbox["this_week"], *inbox["no_rush"]]
        return [each for each in every if each["kind"].startswith("plan.")]

    async def answer(self, card: dict[str, Any], option: str) -> Any:  # noqa: ANN401
        body = {"version": card["version"], "answer": {"template": "choose", "option": option}}
        return await self.api.write(f"/api/decisions/{card['id']}/answer", body)

    async def change(self, title: str, **fields: Any) -> None:  # noqa: ANN401
        """An item's fields, changed in the app."""
        path = f"/api/items/{self.ids[title]}"
        changed = await self.api.api.patch(path, headers=write_headers(), json=fields)
        assert changed.status_code == 200, changed.text

    async def move(self, title: str, starts_at: datetime, ends_at: datetime) -> UUID:
        """A block, moved in the Week, so pinned. Its change set."""
        to = {"starts_at": starts_at.isoformat(), "ends_at": ends_at.isoformat()}
        moved = await self.api.write(f"/api/blocks/{(await self.block(title)).id}/move", to)
        assert moved.status_code == 200, moved.text
        return UUID(moved.json()["change_set_id"])

    async def queued(self) -> int:
        """How many jobs that keep the plan up wait, which this takes away."""
        async with self.work.transaction() as session:
            gone = text("DELETE FROM procrastinate_jobs WHERE task_name = 'plan.keep_up' RETURNING id")
            return len((await session.execute(gone)).all())

    async def poll(self) -> int:
        """An account's sync, as the worker does it: how many jobs it queued to keep the plan up."""
        await self.queued()
        async with self.work.transaction() as session:
            await poll_account(session, self.client, self.desk.copy.account, self.now)
        return await self.queued()

    async def blocks(self) -> dict[str, tuple[datetime, datetime, bool]]:
        """Each planned task's block, and whether it is pinned. For tasks that have one block."""
        names = {item_id: title for title, item_id in self.ids.items()}
        rows = await self.desk.rows(PlannedBlock)
        assert len({row.item_id for row in rows}) == len(rows)
        return {names[row.item_id]: (row.starts_at, row.ends_at, row.pinned) for row in rows}

    async def block(self, title: str) -> PlannedBlock:
        return next(row for row in await self.desk.rows(PlannedBlock) if row.item_id == self.ids[title])

    def events(self) -> dict[str, tuple[str, datetime, datetime]]:
        """What the Jess calendar at Google holds, by event id."""
        kept = self.desk.google.events.kept(self.desk.jess)
        times = {
            key: [datetime.fromisoformat(each[end]["dateTime"]) for end in ("start", "end")]
            for key, each in kept.items()
        }
        return {key: (kept[key]["summary"], start, end) for key, (start, end) in times.items()}

    async def matches(self) -> bool:
        """Every block has its event, at its time, and there is no other."""
        rows = await self.desk.rows(PlannedBlock)
        here = {(row.google_event_id, row.starts_at, row.ends_at) for row in rows}
        return here == {(key, start, end) for key, (_, start, end) in self.events().items()}

    def move_in_google(self, event_id: str, starts_at: datetime, ends_at: datetime) -> None:
        times = {"start": {"dateTime": starts_at.isoformat()}, "end": {"dateTime": ends_at.isoformat()}}
        self.desk.google.edit(self.desk.jess, event_id, **times)

    async def sync(self) -> None:
        """A sync, then the job it queues for the blocks you changed."""
        await self.desk.copy.sync(self.now)
        async with self.work.transaction() as session:
            queued = text("DELETE FROM procrastinate_jobs WHERE task_name = 'blocks.follow_google' RETURNING id")
            assert (await session.execute(queued)).all(), "The sync found a change, so it queues the job"
            await follow_google(session, self.client, self.now)

    async def settle(self, now: datetime) -> None:
        async with self.work.transaction() as session:
            await settle(session, self.client, now)

    async def delete_freed(self) -> UUID:
        """The queued job that deletes a finished task's events, now. Its change set."""
        async with self.work.transaction() as session:
            query = text("SELECT args FROM procrastinate_jobs WHERE task_name = 'blocks.delete_freed' ORDER BY id DESC")
            args = (await session.execute(query)).scalars().first()
            assert args is not None
            change_set_id = UUID(args["change_set_id"])
            await delete_events_of(session, self.client, change_set_id, args["event_ids"], self.now)
        return change_set_id


@asynccontextmanager
async def planning_desk(
    settings: JessSettings, database: Database, user_id: UUID, folder: Path, models: FakeOpenRouter | None = None
) -> AsyncIterator[PlanningDesk]:
    async with calendar_desk(settings, database, user_id, folder, models) as desk:
        desk.jess = (await desk.set_up())["calendar_id"]
        planning = PlanningDesk(desk)
        weekly = [{"day": day, "starts": "09:00", "ends": "18:00"} for day in range(7)]
        await planning.run(AddWindow.model_validate({"name": "Day", "hours": {"weekly": weekly}}))
        yield planning
