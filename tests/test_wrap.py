"""The evening wrap (features §10, §12): what it counts, what it asks, and a day with nothing in it."""

from collections.abc import AsyncIterator
from datetime import datetime
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import text

from jess.commands.decisions.examples import register_examples
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChoosePayload, Option
from jess.commands.layer import Actor, execute
from jess.commands.planning import end_of_day
from jess.commands.planning.settled import TASK
from jess.db.database import Database
from jess.settings import JessSettings
from jess.worker.main import run_worker
from tests.briefing_desk import BriefingDesk, part
from tests.conftest import ScratchDatabase
from tests.planning_desk import at, planning_desk


@pytest.fixture
async def desk(  # noqa: PLR0913, PLR0917 - what a desk is made of
    settings: JessSettings,
    database: Database,
    migrated_database: ScratchDatabase,
    user_id: UUID,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[BriefingDesk]:
    async with planning_desk(settings, database, user_id, tmp_path) as plan:
        yield BriefingDesk(plan, settings, migrated_database, monkeypatch)


async def test_a_day_with_nothing_is_one_line_and_no_notification(desk: BriefingDesk) -> None:
    wrap = (await desk.ship())["wrap"]
    await desk.keep()

    await desk.come(at(24, 18))

    (run,) = await desk.runs(wrap)
    assert len(run["lines"]) == 1
    assert {each["state"] for each in run["parts"]} == {"nothing"}
    assert await desk.told() == []


async def test_the_notification_says_what_the_day_came_to(desk: BriefingDesk) -> None:
    plan = desk.plan
    for title in ("Bank", "Parcel", "Call"):
        await plan.task(title, 60)
    await plan.replan()
    wrap = (await desk.ship())["wrap"]
    await desk.keep()
    plan.now = at(24, 17)
    await desk.finish("Call")

    await desk.come(at(24, 18))

    (run,) = await desk.runs(wrap)
    assert [each["text"] for each in part(run, "Done")["rows"]] == ["Call"]
    assert {each["text"] for each in part(run, "Slipped")["rows"]} == {"Bank", "Parcel"}
    assert await desk.told() == [("Your evening wrap", "One done, two slipped.")]


async def _ask(desk: BriefingDesk, title: str, matter: str, by: datetime | None) -> None:
    """A card raised in the evening of the 24th, as the desk's clock says: a card takes the database's."""
    payload = ChoosePayload(title=title, options=[Option(key=each, label=each) for each in ("yes", "no")])
    kind, _ = register_examples()
    asked = RaiseDecision(kind=kind.name, matter_key=matter, payload=payload, decide_by=by)
    async with desk.plan.work.transaction() as session:
        await execute(session, asked, actor=Actor.JESS)
    with desk.kept.owner_connection() as connection:
        connection.execute("ALTER TABLE decisions DISABLE TRIGGER USER")
        connection.execute("UPDATE decisions SET created_at = %s WHERE matter_key = %s", (at(24, 18), matter))
        connection.execute("ALTER TABLE decisions ENABLE TRIGGER USER")


async def test_a_wrap_at_midnight_is_still_of_the_day_that_ended(desk: BriefingDesk) -> None:
    desk.plan.busy("Dentist", at(25, 14), at(25, 15))
    desk.plan.busy("Concert", at(26, 9), at(26, 10))
    await desk.plan.desk.copy.sync()
    await _ask(desk, "What slipped", f"{TASK}slipped", None)
    await _ask(desk, "Needed tomorrow", "tomorrow", at(25, 20))
    await _ask(desk, "Needed the day after", "after", at(26, 12))

    for now in (at(24, 23), at(25, 0)):
        desk.plan.now = now
        assert await desk.texts("wrap.tomorrow") == ["Dentist"]
        assert await desk.texts("wrap.questions") == ["Needed tomorrow", "What slipped"]


@pytest.mark.parametrize(("done", "asked"), [(2, 0), (3, 2), (5, 3)])
async def test_it_asks_how_long_some_took_never_all(desk: BriefingDesk, done: int, asked: int) -> None:
    for number in range(done):
        await desk.plan.task(f"Task {number}", 15 * (number + 1))
    await desk.finish(*(f"Task {number}" for number in range(done)))

    rows = [each for each in await desk.rows("wrap.done") if each.asks]
    # The longest, where being wrong says the most
    assert {each.text for each in rows} == {f"Task {number}" for number in range(done - asked, done)}


async def test_how_long_it_took_is_kept_on_a_task_that_is_done(desk: BriefingDesk) -> None:
    item_id = await desk.plan.task("Bank", 30)
    refused = await desk.write("POST", f"/items/{item_id}/took", {"took": "longer"}, status=409)
    assert refused["error"] == "not_done"

    await desk.finish("Bank")
    await desk.write("POST", f"/items/{item_id}/took", {"took": "longer"})
    assert (await desk.read(f"/items/{item_id}"))["took"] == "longer"


@pytest.mark.parametrize("found", [True, False])
async def test_it_waits_for_the_new_times_of_what_slipped_but_not_for_long(desk: BriefingDesk, found: bool) -> None:  # noqa: FBT001
    await desk.plan.task("Bank", 60)
    await desk.plan.replan()
    async with desk.plan.work.transaction() as session:
        await end_of_day.turn_on(session, desk.plan.now)
    await run_worker(desk.settings, wait=False, install_signal_handlers=False)
    wrap = (await desk.ship())["wrap"]
    await desk.keep()

    async with desk.plan.work.transaction() as session:
        # The database's clock, not the desk's, said when it is next
        due = text("UPDATE wakes SET due_at = :at FROM routines r WHERE r.id = routine_id AND r.name = :name")
        await session.execute(due, {"at": at(24, 18), "name": end_of_day.NAME})

    async def started() -> list[str]:
        async with desk.plan.work.transaction() as session:
            query = text("SELECT routine FROM runs WHERE trigger = 'wake' ORDER BY started_at, id")
            return list((await session.execute(query)).scalars())

    # Both are due as work ends
    for minute in (0, 1):
        await desk.claim(at(24, 18, minute))
        assert await started() == [end_of_day.NAME]
    if found:
        # The routine, then the job it queues
        for _ in range(2):
            await run_worker(desk.settings, wait=False, install_signal_handlers=False)
    await desk.claim(at(24, 18, 2 if found else 4))
    assert await started() == [end_of_day.NAME, wrap["routine"]]
