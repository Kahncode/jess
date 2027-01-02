"""Coaching (features §10): what the numbers of a week show, and one thing to try, as a part of any routine."""

import json
from collections.abc import AsyncIterator, Sequence
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid7

import pytest

from jess.commands.coaching.seen import Case, Fact, overtime, planned_and_done, slips_most, takes_longer
from jess.commands.items.common import Mode, Preset
from jess.commands.pace.happened import What
from jess.commands.pace.ratios import Finished
from jess.commands.reviews.weeks import nearest_week
from jess.commands.series import clock
from jess.db.database import Database
from jess.db.pace_models import DayTime, FinishedTask
from jess.db.user import require_user
from jess.settings import DataSettings, JessSettings
from jess.tools.executor import call_tool
from tests.agent_run import agent_run
from tests.brain_desk import data_folder
from tests.conftest import ScratchDatabase, write_headers
from tests.fake_openrouter import Reply, calls
from tests.items import item, space
from tests.model_run_rows import MODEL_RUNS
from tests.routine_desk import EMPTY, built_in, own
from tests.skill_desk import SkillDesk, noted, skill_desk

COACHING = {"part": {"type": "built_in", "kind": "coaching"}}
NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
# The example of the skill, as the model answers it: checked once for a version
EXAMPLE = {"thursday_slipped": 5, "says": "count", "feelings": False, "questions": 1}
THURSDAY = date(2026, 12, 24)
WEEK = date(2026, 12, 28)


def planned(what: What, number: int, day: date = THURSDAY, mode: Mode | None = None) -> list[Case]:
    return [Case(day, mode, what)] * number


def worked(number: int, taken: int, said: int = 60, *, resized: bool = True) -> list[Finished]:
    one = Finished(THURSDAY, Mode.DEEP, None, said, planned=taken, spent=taken, resized=resized)
    return [one] * number


def day_of(what: What, minutes: int, days_before: int) -> DayTime:
    return DayTime(day=THURSDAY - timedelta(days=days_before), what=what, minutes=minutes)


def longer(finished: Sequence[Finished]) -> list[Fact]:
    return takes_longer(finished, {}, ())


def full_days(*minutes: int) -> list[Fact]:
    times = [
        each
        for number, done in enumerate(minutes)
        for each in (day_of(What.DONE, done, number), day_of(What.MEETINGS, 60, number))
    ]
    return overtime(times, 360, 0, WEEK, is_soft=True)


@pytest.mark.parametrize(
    ("facts", "said"),
    [
        (planned_and_done(planned(What.DONE, 7) + planned(What.SLIPPED, 5)), ["7 of 12 planned tasks were done"]),
        (planned_and_done(planned(What.DONE, 9) + planned(What.SLIPPED, 3)), []),
        (planned_and_done(planned(What.DONE, 1) + planned(What.SLIPPED, 3)), []),
        (
            planned_and_done(planned(What.EVENT, 3) + planned(What.DONE, 9)),
            ["3 planned tasks were pushed out by events"],
        ),
        (longer(worked(4, 90)), ["Deep work: 1.5 times as long as said, over 4 tasks"]),
        (longer(worked(3, 90)), []),
        (longer(worked(4, 70)), []),
        # Only ticked, each tells half as much
        (longer(worked(4, 90, resized=False)), []),
        (full_days(360, 390, 100), ["2 days went over your limit of 6 h, the longest by 1 h 30"]),
        (full_days(360, 100, 100), []),
        (full_days(310, 310, 310), []),
        (
            slips_most(planned(What.SLIPPED, 5) + planned(What.DONE, 3), WEEK),
            ["5 of 8 tasks planned on Thursdays slipped"],
        ),
        (slips_most(planned(What.SLIPPED, 3) + planned(What.DONE, 2), WEEK), []),
        (slips_most(planned(What.SLIPPED, 4) + planned(What.DONE, 5), WEEK), []),
        # What an event took the place of isn't the day's fault
        (slips_most(planned(What.EVENT, 5) + planned(What.DONE, 3), WEEK), []),
        # No more than on the other days
        (slips_most(planned(What.SLIPPED, 6) + planned(What.SLIPPED, 6, WEEK), WEEK), []),
    ],
)
def test_only_what_is_true_of_enough_cases_is_said(facts: list[Fact], said: list[str]) -> None:
    assert [each.row.text for each in facts] == said


@pytest.fixture
def settings(migrated_database: ScratchDatabase, tmp_path: Path) -> JessSettings:
    return migrated_database.settings().model_copy(update={"data": DataSettings(root=data_folder(tmp_path))})


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[SkillDesk]:
    async with skill_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        yield desk


def coached(*lines: str, ask: int | None = None) -> Reply:
    return calls("final_result", lines=list(lines), ask=ask)


async def a_week(desk: SkillDesk) -> date:
    """Writing took 1.5 times as long as said, and five of the eight tasks planned on one day slipped. That day."""
    async with desk.routines.chats.work.transaction() as session:
        today = clock.now().date()
        day, user = today - timedelta(days=3), {"user_id": await require_user(session)}
        home = await space(session, "Work")
        project = await item(session, "Writing", preset=Preset.PROJECT, space_id=home)
        at = datetime.combine(day, time(9), UTC)
        for number in range(8):
            task = (await item(session, f"Chapter {number}", parent_id=project.id)).id
            of = {"item_id": task, "project_id": project.id, **user}
            what = What.SLIPPED if number < 5 else What.DONE
            times = {"starts_at": at, "ends_at": at + timedelta(minutes=90), "minutes": 90}
            session.add(DayTime(id=uuid7(), day=day, what=what, **of, **times))
            took = {"said_min": 60, "planned_min": 90, "spent_min": 90}
            counted = {"moved": 0, "resized": 1, "split": 0, "slipped": 0, "event_there": 0}
            session.add(FinishedTask(id=uuid7(), done_at=at, day=day, **of, **took, **counted))
    return day


def facts_of(day: date) -> list[str]:
    return [
        "3 of 8 planned tasks were done",
        "Writing: 1.5 times as long as said, over 8 tasks",
        f"5 of 8 tasks planned on {NAMES[day.weekday()]}s slipped",
    ]


async def test_a_week_is_told_with_its_numbers_and_a_yes_changes_the_coming_one_alone(desk: SkillDesk) -> None:
    day, chats = await a_week(desk), desk.routines.chats
    line = "Writing takes 1.5 times as long as said."
    # The example of the skill, a number no row has, then a line that holds
    desk.outside.answers = [
        calls("final_result", **EXAMPLE),
        coached("You lost 37 hours."),
        coached(line, ask=1),
    ]
    run = await desk.routines.run(await desk.routines.add(COACHING))

    (part,) = run["parts"]
    assert [each["text"] for each in part["rows"]] == facts_of(day)
    assert (part["state"], part["text"], run["lines"]) == ("shown", line, None)
    assert "37" in json.dumps(json.loads(desk.outside.calls[-1].content)["messages"][-1])
    asked = part["question"]
    async with chats.work.transaction() as session:
        week = await nearest_week(session, clock.now())
    limit = {"kind": "limit_day", "tasks": 3, "days": [day.weekday()], "week": week.isoformat()}
    assert limit.items() <= asked["rule"]["parameters"].items()
    before = await chats.read("/rules")

    done = await chats.write("POST", f"/coaching/questions/{asked['id']}", {"yes": True})
    (rule,) = [each for each in await chats.read("/rules") if each not in before]
    assert rule["parameters"] == asked["rule"]["parameters"]
    again = f"/api/coaching/questions/{asked['id']}"
    refused = await chats.api.post(again, json={"yes": True}, headers=write_headers())
    assert refused.json()["error"] == "answered_already"

    await desk.routines.undo(done)
    assert await chats.read("/rules") == before
    (now,) = (await chats.read(f"/routines/runs/{run['run_id']}"))["parts"]
    assert now["question"] == asked


async def test_it_says_nothing_of_a_quiet_week_and_no_model_is_called_when_it_is_off(desk: SkillDesk) -> None:
    made = await desk.routines.add(COACHING)
    assert (await desk.routines.run(made))["parts"][0]["state"] == "nothing"
    await a_week(desk)
    off = [{"id": made["parts"][0]["id"], "is_on": False, "part": made["parts"][0]["part"]}, built_in(EMPTY)]
    await desk.routines.change(made, parts=off)
    await desk.routines.run(made)
    assert desk.outside.calls == []


async def test_without_a_model_the_rows_are_there_and_the_parts_after_it_go_on(desk: SkillDesk) -> None:
    day = await a_week(desk)
    desk.outside.answer = 500
    made = await desk.routines.add(COACHING, own("Waiting", "What waits?"))
    run = await desk.routines.run(made)
    coaching, waiting = run["parts"]
    assert ([each["text"] for each in coaching["rows"]], coaching["text"]) == (facts_of(day), None)
    assert (coaching["state"], coaching["question"], waiting["state"]) == ("shown", None, "failed")


async def test_it_has_no_tool_and_no_command_and_never_notifies(
    desk: SkillDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    await a_week(desk)
    asked = noted(monkeypatch)
    made = await desk.routines.add(COACHING)
    desk.outside.answers = [calls("final_result", **EXAMPLE), coached("Tasks slipped."), coached("Tasks slipped.")]
    # Once as a try, then on, when any other part that shows something is a check-in
    await desk.routines.run(made)
    assert (await desk.routines.run(made))["parts"][0]["text"] == "Tasks slipped."
    assert frozenset().union(*asked) == MODEL_RUNS["coaching.run", "yours"].commands
    runs = await desk.routines.rows("SELECT grants, tainted FROM runs WHERE kind <> 'script'")
    assert runs == [{"grants": [], "tainted": False}] * 2
    for request in desk.outside.calls:
        assert [each["function"]["name"] for each in json.loads(request.content)["tools"]] == ["final_result"]
    assert await desk.routines.rows("SELECT id FROM notifications UNION ALL SELECT id FROM decisions") == []


async def test_coach_me_gives_the_same_in_a_chat(desk: SkillDesk) -> None:
    day, work = await a_week(desk), desk.routines.chats.work
    desk.outside.answers = [calls("final_result", **EXAMPLE), coached("Tasks slipped.", ask=1)]
    async with agent_run(work, desk.routines.chats.models.secrets) as held:
        shown = (await call_tool(held, "coaching_read", {})).content
        found: dict[str, Any] = shown.get("content", shown)
        assert [each["text"] for each in found["rows"]] == facts_of(day)
        assert (found["said"], found["to_try"]["rule"]["parameters"]["tasks"]) == ("Tasks slipped.", 3)
        # An objective is chosen there as the user says
        (task,) = await desk.routines.rows("SELECT id FROM items WHERE title = 'Chapter 0'")
        chosen = {"item_ids": [str(task["id"])], "week": found["to_try"]["week"]}
        assert (await call_tool(held, "objectives_choose", chosen)).status == "done"
    assert len(await desk.routines.rows("SELECT id FROM week_objectives")) == 1


async def test_a_yes_for_a_goal_that_is_behind_makes_its_next_step_an_objective(desk: SkillDesk) -> None:
    chats, today = desk.routines.chats, clock.now().date()
    async with chats.work.transaction() as session:
        home, box = await space(session, "Home"), {"time_box_start": today - timedelta(days=50)}
        box |= {"time_box_end": today + timedelta(days=50)}
        goal = await item(session, "A garden to eat from", preset=Preset.GOAL, space_id=home, **box)
        step = await item(session, "Buy planks", parent_id=goal.id, estimate_min=60, tainted=True)
    desk.outside.answers = [calls("final_result", **EXAMPLE), coached("It is at 0%, where 50% is on track.", ask=1)]
    run = await desk.routines.run(await desk.routines.add(COACHING))

    (part,) = run["parts"]
    (row,) = part["rows"]
    assert row["text"] == "A garden to eat from: at 0%, and 50% would be on track"
    assert (part["question"]["rule"], part["question"]["item"]["id"]) == (None, str(step.id))
    # The question quotes the title of a step that came from someone else
    assert part["question"]["untrusted"]
    done = await chats.write("POST", f"/coaching/questions/{part['question']['id']}", {"yes": True})
    chosen = "SELECT item_id, week::text FROM week_objectives"
    assert await desk.routines.rows(chosen) == [{"item_id": step.id, "week": part["question"]["week"]}]
    await desk.routines.undo(done)
    assert await desk.routines.rows(chosen) == []
