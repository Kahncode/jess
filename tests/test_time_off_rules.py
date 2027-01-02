"""What is still fine while you are off (features §7b): said in your words, confirmed with a card, and then planned."""

from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid7

import pytest
from sqlalchemy import text

from jess.commands.calendars.syncing import sync_accounts
from jess.commands.proposals.time_off import KeepTimeOffRules, RuledPeriod
from jess.commands.runs import agents
from jess.commands.scheduling.windows import AddWindow
from jess.commands.series import clock
from jess.commands.spaces import CreateSpace, RenameSpace
from jess.commands.time_off import asks, offering
from jess.commands.time_off.adding import RecordTimeOff
from jess.commands.time_off.rules import TimeOffRules
from jess.db.database import Database
from jess.db.time_off_models import TimeOff
from jess.jobs.queue import DATABASE_CONTEXT_KEY
from jess.settings import JessSettings
from jess.tools.executor import Answered, call_tool
from tests.fake_calendar import ME, event
from tests.fake_openrouter import FakeOpenRouter, Reply, calls
from tests.planning_desk import BRUSSELS, PlanningDesk, planning_desk
from tests.rules_desk import RulesDesk

# To come, by the database's clock too: a card about what is over is closed. The weekdays are those of 2026
NOW = datetime(2037, 12, 24, 11, tzinfo=BRUSSELS)
AWAY = {"eventType": "outOfOffice"}
SAID = "Nothing during the day, small things in the evening, client calls only if really urgent"
EVENING = {"starts": "19:00", "ends": "21:00", "longest_task": 30, "minutes_a_day": 90}
RULES: dict[str, Any] = {
    "blocked": [{"starts": "08:00", "ends": "19:00"}],
    "allowed": [EVENING],
    "exceptions": [{"words": "client calls", "urgent_only": True, "modes": ["call"]}],
}


def at(day: int, hour: int, minute: int = 0) -> datetime:
    """In December 2037. The 24th is a Thursday."""
    return datetime(2037, 12, day, hour, minute, tzinfo=BRUSSELS)


@dataclass
class Off:
    plan: PlanningDesk
    models: FakeOpenRouter

    def off(self, name: str, starts_at: datetime, ends_at: datetime) -> None:
        self.plan.busy(name, starts_at, ends_at, **AWAY)

    async def sync(self) -> None:
        async with self.plan.work.transaction() as session:
            await sync_accounts(session, self.plan.client, [self.plan.desk.copy.account], NOW)

    async def periods(self) -> list[TimeOff]:
        return await self.plan.desk.rows(TimeOff)

    async def confirm(self, rules: dict[str, Any], *periods: TimeOff) -> None:
        """As a yes to the card does."""
        found = periods or await self.periods()
        ruled = tuple(RuledPeriod(time_off_id=each.id, was=None) for each in found)
        kept = TimeOffRules.model_validate(rules)
        await self.plan.run(KeepTimeOffRules(periods=ruled, title="Ski week", words="", rules=kept))

    async def say(self, said: str, rules: dict[str, Any], left_out: tuple[str, ...] = ()) -> Answered:
        """In a chat: the model's rules for these words."""
        self.models.answers = [calls("final_result", rules=rules, left_out=list(left_out))]
        async with RulesDesk(self.plan, None).chat(said) as held:  # type: ignore[arg-type]
            wanted = {"time_off_ids": [str(each.id) for each in await self.periods()], "words": [said]}
            return await call_tool(held, "time_off_propose_rules", wanted, lambda: NOW)

    async def card(self, kind: str = "time_off.rules") -> dict[str, Any] | None:
        found = [each for each in await self.plan.api.cards() if each["kind"] == kind]
        assert len(found) <= 1
        return found[0] if found else None

    async def answer(self, *, yes: bool) -> None:
        card = await self.card()
        assert card is not None
        body = {"version": card["version"], "answer": {"template": "approve", "approved": yes}}
        answered = await self.plan.api.write(f"/api/decisions/{card['id']}/answer", body)
        assert answered.status_code == 200, answered.text

    async def job(self, task: Any, *answers: Reply) -> int:  # noqa: ANN401 - a job
        """Those of this kind that were queued, and how many."""
        self.models.answers = list(answers)
        async with self.plan.work.transaction() as session:
            gone = text("DELETE FROM procrastinate_jobs WHERE task_name = :name RETURNING args")
            queued = (await session.execute(gone, {"name": task.name})).scalars().all()
        context: Any = SimpleNamespace(additional_context={DATABASE_CONTEXT_KEY: self.plan.work.database})
        for args in queued:
            await task.func(context, **args)
        assert self.models.answers == []
        return len(queued)

    async def during(self) -> dict[str, tuple[int, int]]:
        """The day and the hour of what is planned while Work is off."""
        periods = [(each.starts_at, each.ends_at) for each in await self.periods()]
        return {
            title: (starts_at.astimezone(BRUSSELS).day, starts_at.astimezone(BRUSSELS).hour)
            for title, (starts_at, *_) in (await self.plan.blocks()).items()
            if any(first <= starts_at < last for first, last in periods)
        }


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Off]:
    """Today is full, and work is done on any day until 18:00."""
    monkeypatch.setattr(clock, "now", lambda: NOW)
    models = FakeOpenRouter()
    async with planning_desk(settings, database, user_id, tmp_path, models) as plan:
        plan.now = NOW
        monkeypatch.setattr(agents, "SecretsClient", lambda _: plan.client)
        monkeypatch.setattr(plan.client, "close", _nothing)
        await plan.run(RenameSpace(space_id=plan.api.space, name="Work"))
        weekly = [{"day": day, "starts": "09:00", "ends": "18:00"} for day in range(7)]
        await plan.run(AddWindow.model_validate({"name": "Office", "work": True, "hours": {"weekly": weekly}}))
        plan.busy("Course", at(24, 9), at(25, 0))
        yield Off(plan, models)
        monkeypatch.undo()


async def _nothing() -> None:
    """The desk closes its client itself."""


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


async def _only_during(desk: Off) -> None:
    """Two calls that are due while you are off, too long for the evening."""
    desk.off("Ski week", at(25, 0), at(28, 0))
    await desk.sync()
    await desk.confirm(RULES)
    for title in ("Call the client", "Call the dentist"):
        await desk.plan.task(title, 60, mode="call", priority="urgent", due=date(2037, 12, 26))
    await desk.plan.replan()
    await desk.plan.keep(daily=True)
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
    ski, conference = sorted(await desk.periods(), key=lambda each: each.starts_at)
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
    old, _, new = sorted(await desk.periods(), key=lambda each: each.starts_at)
    assert new.rules == old.rules

    changed = TimeOffRules.model_validate(RULES | {"allowed": []})
    was = RuledPeriod(time_off_id=new.id, was=TimeOffRules.model_validate(new.rules))
    await desk.plan.run(KeepTimeOffRules(periods=(was,), title="Ski week", words="", rules=changed))
    old_now, _, new_now = sorted(await desk.periods(), key=lambda each: each.starts_at)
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
