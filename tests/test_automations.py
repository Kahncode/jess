"""Automations (features §9, tech §3.4): listed in their groups, run now, skipped or moved once, paused, a space too."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest
from httpx2 import AsyncClient
from sqlalchemy import select

from jess.commands import Command
from jess.commands.conditions.specs import ItemStatusIs, OnCondition
from jess.commands.items.common import Preset
from jess.commands.items.lifecycle import Complete
from jess.commands.pauses import PauseSpace
from jess.commands.reminders.commands import KIND, AddReminder
from jess.commands.reminders.views import At
from jess.commands.runs.pausing import MoveNextRoutine, PauseRoutine, SetRoutineSpace, SkipNextRoutine
from jess.commands.runs.registry import Outcome, Routine, RunResult, register_routine
from jess.commands.runs.starting import Restart, claim_due_wakes, try_routine
from jess.db.database import Database
from jess.db.models import Decision
from jess.db.reminder_models import Condition
from jess.db.time_models import Run, Wake
from jess.settings import JessSettings, WorkerSettings
from jess.worker.main import run_worker
from tests.conftest import write_headers
from tests.items import item, run, space

UP = Restart.of(WorkerSettings(), up_since=datetime(2026, 1, 1, tzinfo=UTC))  # up for long: no catch-ups


async def tidy(session: Any) -> Outcome:  # noqa: ANN401, ARG001
    return Outcome(result=RunResult.SILENT, output="Tidied")


TIDY = register_routine(
    Routine(
        name="tests.automations.tidy", label="the tidy-up", script=tidy, next_time=lambda at: at + timedelta(days=1)
    )
)
FRESH = register_routine(
    Routine(
        name="tests.automations.fresh", label="the fresh one", script=tidy, next_time=lambda at: at + timedelta(days=1)
    )
)


class Jess:
    def __init__(self, settings: JessSettings, database: Database, user_id: UUID) -> None:
        self.settings, self.database, self.user_id = settings, database, user_id

    async def do[T](self, command: Command[T]) -> T:
        async with self.database.transaction(user_id=self.user_id) as session:
            return await run(session, command)

    async def runs_at(self, at: datetime) -> None:
        async with self.database.transaction(user_id=self.user_id) as session:
            await claim_due_wakes(session, at, UP)
        await run_worker(self.settings, wait=False, install_signal_handlers=False)

    async def wake(self) -> datetime | None:
        async with self.database.transaction(user_id=self.user_id) as session:
            query = select(Wake.due_at).where(Wake.kind == "routine")
            return (await session.execute(query)).scalar_one_or_none()

    async def runs_from_wakes(self) -> int:
        async with self.database.transaction(user_id=self.user_id) as session:
            query = select(Run.id).where(Run.routine == TIDY.name, Run.trigger == "wake")
            return len((await session.execute(query)).all())


@pytest.fixture
async def jess(settings: JessSettings, database: Database, user_id: UUID) -> Jess:
    """The time engine, with the tidy-up on: tried once, so its wake is a day from now."""
    async with database.transaction(user_id=user_id) as session:
        await try_routine(session, TIDY.name)
    await run_worker(settings, wait=False, install_signal_handlers=False)
    return Jess(settings, database, user_id)


@pytest.mark.parametrize(
    ("change", "claims", "ran"),
    [
        ("skip", [timedelta(0)], [False]),
        ("later", [timedelta(0), timedelta(hours=1)], [False, True]),
        ("earlier", [timedelta(hours=-2)], [True]),
    ],
)
async def test_skipping_or_moving_the_next_one_leaves_every_later_time_as_it_was(
    jess: Jess, change: str, claims: list[timedelta], ran: list[bool]
) -> None:
    following = await jess.wake()
    assert following is not None
    if change == "skip":
        await jess.do(SkipNextRoutine(name=TIDY.name))
    else:
        moved = claims[-1]
        await jess.do(MoveNextRoutine(name=TIDY.name, to=following + moved))

    seen = []
    for offset in claims:
        before = await jess.runs_from_wakes()
        await jess.runs_at(following + offset)
        seen.append(await jess.runs_from_wakes() > before)

    assert seen == ran
    assert await jess.wake() == following + timedelta(days=1)


@pytest.mark.parametrize("offline", [False, True], ids=["online", "offline through the pause"])
async def test_a_routine_paused_until_a_day_runs_first_at_its_first_time_from_that_day(
    jess: Jess, api: AsyncClient, *, offline: bool
) -> None:
    first = await jess.wake()
    assert first is not None
    monday = (first + timedelta(days=2)).date()
    await jess.do(PauseRoutine(name=TIDY.name, until=monday))

    listed = {view["routine"]: view for view in (await api.get("/api/automations")).json()}[TIDY.name]
    times = [] if offline else [first, first + timedelta(days=1)]
    for at in times:
        await jess.runs_at(at)
    held = await jess.runs_from_wakes()
    await jess.runs_at(first + timedelta(days=2))

    assert (listed["group"], datetime.fromisoformat(listed["next_at"])) == ("paused", first + timedelta(days=2))
    assert (held, await jess.runs_from_wakes()) == (0, 1)
    async with jess.database.transaction(user_id=jess.user_id) as session:
        assert (await session.execute(select(Decision.kind))).scalars().all() == []  # nothing missed


async def test_a_paused_space_holds_its_routines_and_follow_ups_while_its_reminders_still_come(jess: Jess) -> None:
    first = await jess.wake()
    assert first is not None
    async with jess.database.transaction(user_id=jess.user_id) as session:
        personal = await space(session, "Personal")
        await run(session, SetRoutineSpace(name=TIDY.name, space_id=personal))
        bank = await item(session, "Call the bank", space_id=personal)
        await run(session, AddReminder(item_id=bank.id, when=At(at=first)))
        invoice = await item(session, "Get the invoice", space_id=personal)
        wake = OnCondition(condition=ItemStatusIs(item_id=invoice.id), deadline=first + timedelta(days=3))
        await item(session, "Chase Marta", space_id=personal, preset=Preset.FOLLOW_UP, wake=wake)
        await run(session, Complete(item_id=invoice.id))
        await run(session, PauseSpace(space_id=personal))

    await jess.runs_at(first)

    async with jess.database.transaction(user_id=jess.user_id) as session:
        cards = (await session.execute(select(Decision.payload).where(Decision.kind == KIND))).scalars().all()
        fired = (await session.execute(select(Condition.fired_at))).scalars().all()
    assert [card["title"] for card in cards] == ["Call the bank"]
    assert fired == [None]
    assert await jess.runs_from_wakes() == 0


async def test_automations_are_listed_each_in_one_group_and_run_now_tries_a_routine_never_run(
    jess: Jess, api: AsyncClient
) -> None:
    first = await jess.wake()
    assert first is not None
    async with jess.database.transaction(user_id=jess.user_id) as session:
        work = await space(session, "Work")
        guests = await item(session, "Invite the last guests", space_id=work)
        await run(session, AddReminder(item_id=guests.id, when=At(at=first + timedelta(days=3))))

    automations = (await api.get("/api/automations")).json()
    tried = await api.post(f"/api/automations/routines/{FRESH.name}/run-now", headers=write_headers())
    await run_worker(jess.settings, wait=False, install_signal_handlers=False)
    after = {view["routine"]: view for view in (await api.get("/api/automations")).json() if view["routine"]}

    listed = {(view["kind"], view["name"]): view for view in automations}
    tidy_view, fresh_view = listed["routine", "The tidy-up"], listed["routine", "The fresh one"]
    reminder = listed["reminder", "Invite the last guests"]
    assert (tidy_view["group"], tidy_view["last_result"]) == ("later", "silent")
    assert datetime.fromisoformat(tidy_view["next_at"]) == first
    assert (fresh_view["group"], fresh_view["next_at"], fresh_view["last_result"]) == ("not_on_yet", None, None)
    assert (reminder["group"], datetime.fromisoformat(reminder["next_at"])) == ("later", first + timedelta(days=3))
    assert tried.status_code == 200
    assert (after[FRESH.name]["group"], after[FRESH.name]["last_result"]) == ("later", "silent")


async def test_the_spaces_say_which_is_paused_and_until_when(api: AsyncClient) -> None:
    personal = (await api.post("/api/spaces", json={"name": "Personal"}, headers=write_headers())).json()["value"]
    until = (datetime.now(UTC) + timedelta(days=10)).date().isoformat()
    await api.post(f"/api/spaces/{personal['id']}/pause", json={"until": until}, headers=write_headers())

    paused = {space["name"]: space["paused"] for space in (await api.get("/api/spaces")).json()}
    await api.post(f"/api/spaces/{personal['id']}/resume", headers=write_headers())
    resumed = {space["name"]: space["paused"] for space in (await api.get("/api/spaces")).json()}

    assert paused["Personal"]["until"].startswith(until)
    assert resumed["Personal"] is None
