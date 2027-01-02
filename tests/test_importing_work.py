"""What ran by itself elsewhere goes on in Jess (features §4b): routines, off, and scripts and skills written again."""

import sys
from collections.abc import AsyncIterator, Callable, Mapping
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.commands.importing import making
from jess.commands.library.recorded import NotCheckedError
from jess.commands.runs.routines import NotReadyError
from jess.db.database import Database
from jess.library.bench import Bench
from jess.sandbox.running import NoSandboxError
from jess.settings import DataSettings, JessSettings
from tests.brain_desk import data_folder
from tests.conftest import ScratchDatabase
from tests.importing_work_desk import DUMP, FAILS, FETCH, JOBS, WorkDesk, bills, jobs, said, script, work_desk

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="files are read on Linux only")
ALL_MADE = {"fetch_bills": "made", "add_up_bills": "made", "bills": "made"}


@pytest.fixture
def settings(migrated_database: ScratchDatabase, tmp_path: Path) -> JessSettings:
    return migrated_database.settings().model_copy(update={"data": DataSettings(root=data_folder(tmp_path))})


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[WorkDesk]:
    async with work_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        yield desk


async def test_a_job_with_its_scripts_and_its_skill_is_one_routine_off_until_it_was_tried(desk: WorkDesk) -> None:
    await desk.start()
    things = await desk.things()
    assert [each["becomes"]["kind"] for each in things] == ["script", "script", "skill", "routine"]
    assert "library/scripts/fetch_bills.py" not in await desk.library()
    await desk.keep()

    assert await desk.makings() == ALL_MADE
    assert {"library/scripts/fetch_bills.py", "library/scripts/add_up_bills.py"} <= (await desk.library()).keys()
    routine = (await desk.routines())["Bills"]
    assert (routine["is_on"], len(routine["parts"])) == (False, 3)
    assert not any(each["part_gone"] for each in routine["parts"])
    # Keep was the yes to them: no change was asked about again
    assert list(await desk.run("SELECT id FROM decisions WHERE kind = 'library.change'")) == []

    # Told once, however often the worker looks
    await desk.going.look_after()
    (ready,) = await desk.going.cards("imports.routine_ready")
    assert ready["payload"]["title"] == '"Bills" is ready. Try it?'
    await desk.going.answer(ready)
    runs = (await desk.run("SELECT trigger FROM runs WHERE routine = :name", name=routine["runs_as"])).scalars()
    assert list(runs) == ["test_fire"]
    assert not (await desk.routines())["Bills"]["is_on"]
    await desk.going.look_after()
    assert await desk.going.cards("imports.routine_ready") == []


async def test_what_jess_does_already_becomes_nothing_with_why(desk: WorkDesk) -> None:
    def reads(at: Mapping[str, int]) -> list[dict[str, Any]]:
        return [said("nothing", [at["plan week.py"]], "It planned the week.", why="I plan your week already")]

    desk.reads, desk.going.parts = reads, {("plan week.py",): "work"}
    import_id = await desk.start({"plan week.py": b"print('plan the week')"})
    # What the reader is told Jess has: enough to know
    assert "The routines there are" in desk.read[0]
    query = "SELECT outcome, why FROM import_things"
    ((outcome, why),) = [tuple(each) for each in await desk.run(query)]
    assert outcome == "left_out"
    assert why == "It planned the week. I plan your week already"
    if await desk.going.cards():
        await desk.keep()
    assert await desk.going.decided(import_id) == {"left_out": 1}
    assert await desk.routines() == {}


async def test_one_that_cant_be_made_is_never_used_and_its_routine_cant_be_tried(desk: WorkDesk) -> None:
    desk.writes = {"add_up_bills": script("add_up_bills", FAILS)}
    await desk.start()
    await desk.keep()

    assert await desk.makings() == ALL_MADE | {"add_up_bills": "failed"}
    assert desk.written.count("add_up_bills") == 3
    assert "library/scripts/add_up_bills.py" not in await desk.library()
    routine = (await desk.routines())["Bills"]
    refused = await desk.try_it(routine)
    assert (refused.status_code, refused.json()["error"]) == (409, "part_not_ready")
    with pytest.raises(NotReadyError, match="Add up bills"):
        await desk.turn_on(routine)
    assert await desk.going.cards("imports.routine_ready") == []

    (card,) = await desk.going.cards("imports.cant_make")
    assert card["payload"]["title"] == 'I couldn\'t make "add up bills". Leave it out?'
    assert "What is missing: A way to see the bills without signing in" in card["payload"]["line"]
    # No, then: it is tried again, and works this time
    desk.writes = {}
    await desk.going.answer(card, yes=False)
    assert await desk.makings() == ALL_MADE
    assert len(await desk.going.cards("imports.routine_ready")) == 1


async def test_what_was_written_waits_while_it_cant_be_checked_again(
    desk: WorkDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    use, passing = making.use_draft, [NoSandboxError("it doesn't answer"), NotCheckedError()]

    async def away_at_first(bench: Bench, draft_id: UUID) -> object:
        if passing:
            raise passing.pop(0)
        return await use(bench, draft_id)

    monkeypatch.setattr(making, "use_draft", away_at_first)
    await desk.start()
    await desk.keep()
    # The first two each met one of them
    assert await desk.makings() == ALL_MADE | {"fetch_bills": "written", "add_up_bills": "written"}
    # Not before its time, however often the worker looks
    await desk.going.look_after()
    assert (await desk.makings())["fetch_bills"] == "written"

    await desk.run("UPDATE procrastinate_jobs SET scheduled_at = now() WHERE status = 'todo'")
    await desk.going.work()
    assert await desk.makings() == ALL_MADE
    assert sorted(desk.written) == sorted(ALL_MADE)
    assert await desk.going.cards("imports.cant_make") == []


async def test_left_out_its_routine_goes_on_without_it(desk: WorkDesk) -> None:
    desk.writes = {"add_up_bills": script("add_up_bills", FAILS)}
    import_id = await desk.start()
    await desk.keep()
    (card,) = await desk.going.cards("imports.cant_make")
    await desk.going.answer(card)
    routine = (await desk.routines())["Bills"]
    assert [each["part"].get("script") or each["part"].get("skill") for each in routine["parts"]] == [
        "fetch_bills",
        "bills",
    ]
    assert len(await desk.going.cards("imports.routine_ready")) == 1
    assert await desk.going.decided(import_id) == {"kept": 3, "left_out": 1}


async def test_a_job_that_was_to_run_once_is_a_reminder(desk: WorkDesk) -> None:
    def reads(at: Mapping[str, int]) -> list[dict[str, Any]]:
        return [said("reminder", [at[JOBS]], title="Renew the passport", at="2097-03-04T09:00:00+01:00")]

    desk.reads, desk.going.parts = reads, {(JOBS,): "work"}
    await desk.start({JOBS: jobs("Passport")})
    await desk.keep()
    assert await desk.going.titles() == ["Renew the passport"]
    assert (await desk.run("SELECT count(*) FROM reminders")).scalar_one() == 1
    assert await desk.routines() == {}


async def test_imported_again_only_what_changed_is_asked_about(desk: WorkDesk) -> None:
    await desk.start()
    await desk.keep()
    was = (await desk.routines())["Bills"]
    again = await desk.start()
    assert await desk.going.cards() == []
    assert await desk.going.decided(again) == {"kept": 4}

    # The time of the job is another there
    def reads(at: Mapping[str, int]) -> list[dict[str, Any]]:
        schedule = {"kind": "at_time", "at": "09:30", "days": [0, 3]}
        parts = [{"type": "script", "script": "fetch_bills"}, {"type": "skill", "skill": "bills"}]
        return [said("routine", [at[JOBS]], name="Bills", schedule=schedule, parts=parts)]

    desk.reads, written = reads, len(desk.told)
    desk.going.parts = {(JOBS,): "work"}
    await desk.start(DUMP | {JOBS: jobs("Bills", when="09:30")})
    (thing,) = await desk.things()
    assert thing["becomes"]["same_as"] == was["id"]
    await desk.keep()
    now = await desk.routines()
    assert list(now) == ["Bills"]
    assert (now["Bills"]["id"], now["Bills"]["schedule"]["at"][:5]) == (was["id"], "09:30")
    assert len(desk.told) == written


async def test_a_routine_of_many_parts_is_told_of_again_once_it_has_one_more(desk: WorkDesk) -> None:
    parts: list[dict[str, Any]] = [{"type": "own", "name": f"Part {each}", "words": "Say hello"} for each in range(6)]
    more = list[Callable[[Mapping[str, int]], dict[str, Any]]]()

    def reads(at: Mapping[str, int]) -> list[dict[str, Any]]:
        schedule = {"kind": "at_time", "at": "08:00", "days": [0]}
        return [said("routine", [at[JOBS]], name="Bills", schedule=schedule, parts=parts), *(each(at) for each in more)]

    desk.reads, desk.going.parts = reads, {(JOBS,): "work"}
    await desk.start({JOBS: jobs("Bills")})
    await desk.keep()
    (ready,) = await desk.going.cards("imports.routine_ready")
    await desk.going.answer(ready, yes=False)

    parts.append({"type": "script", "script": "fetch_bills"})
    more.append(lambda at: said("script", [at[FETCH]], "Gets the bills", name="fetch_bills"))
    desk.going.parts = {(JOBS, FETCH): "work"}
    await desk.start({JOBS: jobs("Bills", when="09:30"), FETCH: DUMP[FETCH]})
    await desk.keep()
    assert len((await desk.routines())["Bills"]["parts"]) == 7
    assert len(await desk.going.cards("imports.routine_ready")) == 1


async def test_a_yes_taken_back_leaves_nothing_to_write(desk: WorkDesk) -> None:
    await desk.start()
    (card,) = await desk.going.cards()
    body = {"version": card["version"], "answer": {"template": "confirm", "confirmed": True}}
    done = await desk.going.write("POST", f"/api/decisions/{card['id']}/answer", body)
    # Before the worker wrote anything
    undone = await desk.going.write("POST", f"/api/activity/{done.json()['change_set_id']}/undo", {})
    assert undone.status_code == 200, undone.text
    await desk.going.work()
    assert (desk.told, await desk.routines()) == ([], {})
    assert "library/scripts/fetch_bills.py" not in await desk.library()


async def test_a_yes_taken_back_once_all_is_made_takes_the_routine_back(desk: WorkDesk) -> None:
    await desk.start()
    kept = await desk.keep()
    undone = await desk.going.write("POST", f"/api/activity/{kept}/undo", {})
    assert undone.status_code == 200, undone.text
    assert await desk.routines() == {}
    # In use already, each has an Undo of its own
    assert "library/scripts/fetch_bills.py" in await desk.library()
    # Kept again, they aren't written twice
    written = len(desk.written)
    await desk.keep()
    assert len(desk.written) == written
    assert not any(each["part_gone"] for each in (await desk.routines())["Bills"]["parts"])


async def test_the_cleanup_task_names_the_job_of_each_routine_turned_on(desk: WorkDesk) -> None:
    await desk.start()
    await desk.keep()
    (offer,) = await desk.going.cards("imports.cleanup")
    await desk.going.answer(offer)

    async def notes() -> str:
        return (await desk.run("SELECT body FROM items WHERE origin_kind = 'import'")).scalar_one()

    line = f"Jess runs Bills ({JOBS}, number 1) now. Stop it there."
    assert "Jess doesn't run these yet" in await notes()
    assert line not in await notes()

    routine = (await desk.routines())["Bills"]
    await desk.turn_on(routine)
    await desk.going.look_after()
    await desk.going.look_after()
    assert (await notes()).count(line) == 1


async def test_what_a_routine_needs_is_written_first(desk: WorkDesk) -> None:
    def reads(at: Mapping[str, int]) -> list[dict[str, Any]]:
        return [said("script", [at["alone.py"]], "Counts", name="a_count"), *bills(at)]

    desk.reads = reads
    desk.going.parts = {("alone.py", "réglages/", "my scripts/", "skills/"): "work"}
    await desk.start(DUMP | {"alone.py": b"print(1)"})
    await desk.keep()
    assert desk.written == ["fetch_bills", "add_up_bills", "bills", "a_count"]
