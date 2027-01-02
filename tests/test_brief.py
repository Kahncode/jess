"""The morning brief (features §10): what matters most, what it leaves out, and that it comes, once, while it is useful."""

from collections.abc import AsyncIterator
from datetime import date, datetime
from pathlib import Path
from uuid import UUID

import pytest

from jess.commands.items.lifecycle import Complete, Drop
from jess.commands.items.waiting import SetWaiting
from jess.commands.objectives.commands import ChooseForWeek
from jess.db.database import Database
from jess.settings import JessSettings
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


async def test_what_matters_is_what_would_miss_its_date_then_the_objectives_then_by_priority(
    desk: BriefingDesk,
) -> None:
    plan = desk.plan
    await plan.task("Urgent one", priority="urgent")
    await plan.task("Low one", priority="low")
    objective = await plan.task("The week's own")
    await plan.task("Due tomorrow", due=date(2026, 12, 25), priority="low")
    # Each would come first, if it could be done
    for title in ("Waits", "Done", "Dropped"):
        await plan.task(title, due=date(2026, 12, 24), priority="urgent")
    await plan.run(SetWaiting(item_id=plan.ids["Waits"], who="Ada", what="the key", chase_on=date(2026, 12, 28)))
    await plan.run(Complete(item_id=plan.ids["Done"]))
    await plan.run(Drop(item_id=plan.ids["Dropped"]))
    await plan.run(ChooseForWeek(week=date(2026, 12, 21), item_ids=(objective,)))

    first = await desk.rows("brief.matters")
    assert [each.text for each in first] == ["Due tomorrow", "The week's own", "Urgent one"]
    assert await desk.rows("brief.matters") == first
    # What is coming up says it too, the soonest first, whether or not it can be done now
    assert await desk.texts("brief.coming") == ["Waits", "Due tomorrow"]


async def test_a_project_is_one_line_with_its_next_step(desk: BriefingDesk) -> None:
    project = await desk.plan.task("The move", None, priority="high")
    await desk.plan.task("Call the bank", parent_id=project, priority="high")

    (row,) = await desk.rows("brief.matters")
    assert (row.text, row.note) == ("The move", "Next: Call the bank")


async def test_a_long_appointment_conflicts_with_each_it_overlaps(desk: BriefingDesk) -> None:
    desk.plan.now = at(24, 8)
    for title, starts, ends in (("Offsite", 9, 17), ("Call", 10, 11), ("Dentist", 14, 15), ("Dinner", 17, 19)):
        desk.plan.busy(title, at(24, starts), at(24, ends))
    await desk.plan.desk.copy.sync()

    conflicts = [each for each in await desk.texts("brief.day") if "same time" in each]
    assert conflicts == ["“Offsite” and “Call” are at the same time", "“Offsite” and “Dentist” are at the same time"]


async def test_the_card_kept_turns_them_on_but_for_those_turned_off(desk: BriefingDesk) -> None:
    ships = await desk.ship()
    assert {key: each["is_on"] for key, each in ships.items()} == {
        "brief": False,
        "return_briefing": False,
        "wrap": False,
        "weekly_review": False,
        "goals_review": False,
    }
    assert await desk.ship() == ships

    kept = await desk.keep(ships["wrap"]["id"])
    assert kept["value"]["marks"]["routines"] == "confirmed"
    is_on = {key: each["is_on"] for key, each in (await desk.shipped()).items()}
    assert is_on == {
        "brief": True,
        "return_briefing": True,
        "wrap": False,
        "weekly_review": False,
        "goals_review": False,
    }

    await desk.write("POST", f"/activity/{kept['change_set_id']}/undo")
    assert not (await desk.shipped())["brief"]["is_on"]
    # One you removed is yours to be without
    await desk.write("DELETE", f"/routines/{ships['brief']['id']}")
    assert (await desk.ship()).keys() == {"return_briefing", "wrap", "weekly_review", "goals_review"}


@pytest.mark.parametrize(
    ("back", "comes"), [(at(25, 9), True), (at(25, 11), True), (at(25, 13), False)], ids=["on time", "late", "missed"]
)
async def test_a_brief_comes_once_and_only_until_noon(desk: BriefingDesk, back: datetime, comes: bool) -> None:  # noqa: FBT001
    """The day starts at nine. There is no model to word it, and no mailbox to speak of."""
    await desk.plan.task("Renew the passport", priority="high")
    ships = await desk.ship()
    brief = ships["brief"]
    await desk.keep(ships["wrap"]["id"])

    for _ in range(2):
        await desk.come(back, up_since=None if back == at(25, 9) else back)

    runs, cards = await desk.runs(brief), (await desk.read("/decisions")).values()
    missed = [each for group in cards for each in group if "missed" in each["kind"]]
    assert (len(runs), len(missed)) == ((1, 0) if comes else (0, 1))
    if comes:
        (run,) = runs
        assert [each["text"] for each in part(run, "What matters most")["rows"]] == ["Renew the passport"]
        assert (run["lines"], part(run, "Messages to answer")["state"]) == (None, "nothing")
        assert [title for title, _ in await desk.told()] == ["Your morning brief"]
