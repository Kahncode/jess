"""What is still fine while you are off (features §7b): said in your words, confirmed with a card, and then planned."""

from collections.abc import AsyncIterator
from datetime import date, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid7

import pytest

from jess.commands.proposals.time_off import KeepTimeOffRules, RuledPeriod
from jess.commands.spaces import CreateSpace
from jess.commands.time_off import asks, offering
from jess.commands.time_off.adding import RecordTimeOff
from jess.commands.time_off.rules import TimeOffRules
from jess.db.database import Database
from jess.settings import JessSettings
from jess.tools.executor import call_tool
from tests.fake_calendar import ME, event
from tests.fake_openrouter import calls
from tests.planning_desk import BRUSSELS
from tests.rules_desk import RulesDesk
from tests.time_off_desk import EVENING, NOW, RULES, SAID, Off, at, off_desk


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Off]:
    async with off_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        yield desk


async def test_your_words_are_rules_you_confirm_and_the_days_shown_are_those_planned(desk: Off) -> None:
    desk.off("Ski week", at(25, 0), datetime(2038, 1, 2, tzinfo=BRUSSELS))
    await desk.sync()
    for title, minutes in {"Invoice": 30, "Quote": 30, "Badge": 30, "Form": 30, "Report": 60}.items():
        await desk.plan.task(title, minutes)
    said = await desk.say(SAID, RULES)

    assert said.status == "done", said.content
    card = await desk.card()
    assert card is not None
    assert [(each["label"], each["value"]) for each in card["payload"]["facts"]] == [
        ("Off in", "Work"),
        ("08:00 to 19:00", "Nothing"),
        ("19:00 to 21:00", "Tasks, 30 min each at most, 1 h 30 a day together"),
        ("Any other time", "Nothing is planned"),
        ("Client calls", "Only urgent ones (calls), and I ask you first"),
        ("Can reach you", "Failures and reminders you asked for"),
    ]
    days = card["beside"]["days"]
    assert [(each["which"], each["day"]) for each in days] == [
        ("before", "2037-12-24"),
        ("typical", "2037-12-25"),
        ("back", "2038-01-02"),
    ]
    # Before the yes, fully off
    await desk.plan.replan()
    assert await desk.during() == {}

    await desk.answer(yes=True)
    await desk.plan.replan()
    planned = await desk.during()
    # Three fill an evening, the fourth waits for the next one, and the hour has none
    assert sorted(day for day, _ in planned.values()) == [25, 25, 25, 26]
    assert "Report" not in planned
    assert {hour for _, hour in planned.values()} <= {19, 20}
    shown = {(each["title"], datetime.fromisoformat(each["starts_at"])) for each in days[1]["planned"]}
    assert shown == {(title, (await desk.plan.blocks())[title][0]) for title, (day, _) in planned.items() if day == 25}
    assert [each["title"] for each in days[2]["planned"]] == ["Report"]


async def test_a_no_leaves_it_fully_off_and_what_no_rule_says_is_asked(desk: Off) -> None:
    desk.off("Ski week", at(25, 0), at(28, 0))
    await desk.sync()
    asked = await desk.say("Small things in the evening, if it rains", {"allowed": [EVENING]}, ("if it rains",))
    assert asked.content["left_out"] == ["if it rains"]
    assert await desk.card() is None

    await desk.say(SAID, RULES)
    await desk.answer(yes=False)
    await desk.plan.task("Invoice", 30)
    await desk.plan.replan()
    assert await desk.during() == {}
    # Only what you wrote makes a rule
    async with RulesDesk(desk.plan, None).chat("I'm off next week") as held:  # type: ignore[arg-type]
        wanted = {"time_off_ids": [str((await desk.periods())[0].id)], "words": ["Work all day"]}
        refused = await call_tool(held, "time_off_propose_rules", wanted, lambda: NOW)
    assert refused.status != "done"


async def test_what_you_say_next_makes_a_new_version_of_the_card(desk: Off) -> None:
    desk.off("Ski week", at(25, 0), at(28, 0))
    await desk.sync()
    await desk.say(SAID, RULES)
    first = await desk.card()
    await desk.say("An hour in the evening is fine", RULES | {"allowed": [EVENING | {"longest_task": 60}]})
    second = await desk.card()
    assert first is not None
    assert second is not None
    assert "60" not in str(first["payload"])
    assert "1 h each at most" in str(second["payload"])
    body = {"version": first["version"], "answer": {"template": "approve", "approved": True}}
    stale = await desk.plan.api.write(f"/api/decisions/{first['id']}/answer", body)
    assert stale.status_code in {404, 409}
    assert [each.confirmed for each in await desk.periods()] == [False]


async def _due_during(desk: Off) -> None:
    """Two calls that are due while you are off, too long for the evening: what they are is to be asked."""
    desk.off("Ski week", at(25, 0), at(28, 0))
    await desk.sync()
    await desk.confirm(RULES)
    for title in ("Call the client", "Call the dentist"):
        await desk.plan.task(title, 60, mode="call", priority="urgent", due=date(2037, 12, 26))
    await desk.plan.replan()
    await desk.plan.keep(daily=True)


async def _only_during(desk: Off) -> None:
    await _due_during(desk)
    # In the order they were added: only the first is a client's
    yes, no = calls("final_result", of_kind=True), calls("final_result", of_kind=False)
    assert await desk.job(asks.look, yes, no) == 1
    await desk.plan.keep(daily=True)


async def test_an_urgent_client_call_that_fits_nowhere_else_asks_once_and_a_dentists_never_does(desk: Off) -> None:
    await _only_during(desk)
    # Each asked about by itself, and its card says so; nothing was planned
    cards = await desk.plan.cards()
    (card,) = [each for each in cards if "time off" in each["payload"]["title"]]
    assert card["payload"]["title"] == '"Call the client" only fits during your time off'
    assert await desk.during() == {}
    # No answer by then leaves it as it is
    assert datetime.fromisoformat(card["decide_by"]) == at(25, 0) == datetime.fromisoformat(card["expires_at"])
    await desk.plan.keep(daily=True)
    assert len(await desk.plan.cards()) == len(cards)
    assert await desk.job(asks.look) == 0

    answered = await desk.plan.answer(card, "move")
    assert answered.status_code == 200, answered.text
    await desk.plan.replan()
    # That very thing, and it stays there
    assert list(await desk.during()) == ["Call the client"]
    undone = await desk.plan.api.write(f"/api/activity/{answered.json()['change_set_id']}/undo")
    assert undone.status_code == 200, undone.text
    await desk.plan.replan()
    assert await desk.during() == {}


async def test_a_kind_that_got_no_answer_is_asked_again_later_and_the_others_still_are(desk: Off) -> None:
    await _due_during(desk)
    # Neither the answer nor its one retry is of the type; the second task is asked about all the same
    wrong = [calls("final_result", of_kind="perhaps") for _ in range(2)]
    assert await desk.job(asks.look, *wrong, calls("final_result", of_kind=False)) == 1

    await desk.plan.keep(daily=True)
    assert await desk.job(asks.look) == 0
    assert not [each for each in await desk.plan.cards() if "time off" in each["payload"]["title"]]
    desk.plan.now = NOW + timedelta(hours=6)
    await desk.plan.keep(daily=True)
    assert await desk.job(asks.look, calls("final_result", of_kind=True)) == 1
    await desk.plan.keep(daily=True)
    titles = [each["payload"]["title"] for each in await desk.plan.cards() if "client" in each["payload"]["title"]]
    assert titles == ['"Call the client" only fits during your time off']


async def test_keeping_the_time_off_is_not_asked_again(desk: Off) -> None:
    await _only_during(desk)
    [card] = [each for each in await desk.plan.cards() if "time off" in each["payload"]["title"]]
    assert (await desk.plan.answer(card, "leave")).status_code == 200
    await desk.plan.replan()
    await desk.plan.keep(daily=True)
    assert await desk.during() == {}
    assert [each for each in await desk.plan.cards() if "client" in each["payload"]["title"]] == []


async def test_the_next_ski_week_is_offered_a_copy_of_the_last_ones_rules(desk: Off) -> None:
    desk.off("Ski week 2037", at(25, 0), at(26, 0))
    desk.off("Conference", at(26, 0), at(27, 0))
    await desk.sync()
    ski, conference = await desk.periods()
    await desk.confirm(RULES, ski)
    await desk.plan.run(
        KeepTimeOffRules(
            periods=(RuledPeriod(time_off_id=conference.id, was=None),),
            title="Conference",
            words="",
            rules=TimeOffRules(),
        )
    )
    later = datetime(2038, 2, 1, tzinfo=BRUSSELS), datetime(2038, 2, 6, tzinfo=BRUSSELS)
    desk.off("Ski week 2038", *later)
    await desk.sync()
    assert await desk.job(offering.propose) == 1
    card = await desk.card()
    assert card is not None
    assert ("From", "The rules of your last time off like this one") in [
        (each["label"], each["value"]) for each in card["payload"]["facts"]
    ]
    # Once
    await desk.sync()
    assert await desk.job(offering.propose) == 0
    await desk.answer(yes=True)
    old, _, new = await desk.periods()
    assert new.rules == old.rules

    changed = TimeOffRules.model_validate(RULES | {"allowed": []})
    was = RuledPeriod(time_off_id=new.id, was=TimeOffRules.model_validate(new.rules))
    await desk.plan.run(KeepTimeOffRules(periods=(was,), title="Ski week", words="", rules=changed))
    old_now, _, new_now = await desk.periods()
    assert (old_now.rules, new_now.rules) == (old.rules, changed.model_dump(mode="json"))


async def test_the_words_given_with_the_days_are_proposed_for_both_spaces_in_one_card(desk: Off) -> None:
    mine = (await desk.plan.run(CreateSpace(name="Personal"))).id
    desk.plan.desk.google.events.put(ME, event("Ski week", "2037-12-25", "2037-12-28"))

    for space in (desk.plan.api.space, mine):
        said = {"effect_id": uuid7(), "summary": "Off", "space_id": space, "calendar_id": ME, "event_id": "Ski week"}
        days = {"starts_on": date(2037, 12, 25), "ends_on": date(2037, 12, 28), "description": SAID}
        await desk.plan.run(RecordTimeOff.model_validate(said | days))
    await desk.sync()
    assert await desk.job(offering.propose, calls("final_result", rules=RULES, left_out=[])) == 1
    card = await desk.card()
    assert card is not None
    assert sorted(card["beside"]["spaces"]) == ["Personal", "Work"]
    await desk.answer(yes=True)
    assert [each.confirmed for each in await desk.periods()] == [True, True]
