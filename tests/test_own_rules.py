"""Planning rules in your own words (features §7, tech §3.6): asked in the sandbox, kept, and never followed before a yes."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import text

from jess.commands.planning import own_answers
from jess.commands.proposals.own_words import KeepOwnWords
from jess.commands.runs.leases import HeldRun
from jess.commands.scheduling.kinds import OwnWordsRule
from jess.commands.scheduling.rules import list_rules
from jess.db.database import Database
from jess.sandbox.client import Ended, Program
from jess.settings import DataSettings, JessSettings
from jess.tools.executor import Answered, call_tool
from tests.agent_run import agent_run
from tests.brain_desk import data_folder
from tests.code_desk import code_desk
from tests.conftest import ScratchDatabase, write_headers
from tests.library_desk import LibraryDesk, library_desk
from tests.planning_desk import PlanningDesk, at, planning_desk

SAID = "No calls on Friday afternoons"
SCRIPT = '''"""{about}."""

from datetime import time

from library.planning import Times, Week, between


class Given(Week):
    pass


class Answer(Times):
    pass


def run(given: Given) -> Answer:
    {body}
'''
FRIDAYS = "return Answer(refused=[between(each, time(12), time(0)) for each in given.days if each.weekday() == 4])"
BROKEN = {
    "never ends": ("while True:\n        pass", "in time"),
    "memory": ("held = []\n    while True:\n        held.append(bytearray(10_000_000))", "memory"),
    "not times": ('return "Fridays"', "ValidationError"),
    # An event's title may be someone else's words: no error repeats them
    "quotes": ("raise ValueError(given.model_dump_json())", "ValueError, line 17"),
}


def its_tests(name: str) -> str:
    return f"from library.scripts.{name} import run\n\n\ndef test_it() -> None:\n    assert run\n"


@dataclass
class RulesDesk:
    plan: PlanningDesk
    library: LibraryDesk
    # Each run of the sandbox that asked rules: how many
    ran: list[int] = field(default_factory=list)

    @asynccontextmanager
    async def chat(self, said: str = SAID) -> AsyncIterator[HeldRun]:
        async with agent_run(self.plan.work, self.plan.client) as held:
            async with self.plan.work.transaction() as session:
                chat = (
                    "INSERT INTO chats (id, user_id, title) SELECT uuidv7(), user_id, 'Rules' FROM runs WHERE id = :run"
                )
                values = {"run": held.id, "said": said}
                chat_id = (await session.execute(text(f"{chat} RETURNING id"), values)).scalar_one()
                values |= {"chat": chat_id}
                await session.execute(text("UPDATE runs SET chat_id = :chat WHERE id = :run"), values)
                message = (
                    "INSERT INTO messages (id, user_id, chat_id, author, text, run_id)"
                    " SELECT uuidv7(), user_id, :chat, 'you', :said, :run FROM runs WHERE id = :run"
                )
                await session.execute(text(message), values)
            yield held

    async def write(self, held: HeldRun, name: str, body: str, about: str = "When not to call") -> Answered:
        script = SCRIPT.format(body=body, about=about)
        files = [
            {"path": f"library/scripts/{name}.py", "text": script},
            {"path": f"library/scripts/{name}_test.py", "text": its_tests(name)},
        ]
        return await self.library.write(held, files)

    async def propose(self, body: str = FRIDAYS, name: str = "friday_calls", **more: Any) -> Answered:  # noqa: ANN401
        """In a chat where you said it: the script, then the card."""
        async with self.chat() as held:
            written = await self.write(held, name, body)
            assert written.status == "done", written.content
            asked = {"words": SAID, "script": name, "strength": "always", "applies_to": {"mode": "call"}, **more}
            return await call_tool(held, "rules_propose_own_words", asked, lambda: self.plan.now)

    async def card(self) -> dict[str, Any]:
        inbox = (await self.plan.api.api.get("/api/decisions")).json()
        every = [*inbox["today"], *inbox["this_week"], *inbox["no_rush"]]
        [card] = [each for each in every if each["kind"].startswith("proposals.")]
        return card

    async def say_yes(self) -> dict[str, Any]:
        """The rule there is then."""
        card = await self.card()
        body = {"version": card["version"], "answer": {"template": "approve", "approved": True}}
        said = await self.plan.api.write(f"/api/decisions/{card['id']}/answer", body)
        assert said.status_code == 200, said.text
        [rule] = await self.rules()
        return rule

    async def rules(self) -> list[dict[str, Any]]:
        every = (await self.plan.api.api.get("/api/rules")).json()
        return [each for each in every if each["parameters"]["kind"] == "own_words"]

    async def change(self, rule: dict[str, Any], **changes: Any) -> None:  # noqa: ANN401
        path = f"/api/rules/{rule['id']}"
        assert (await self.plan.api.api.patch(path, headers=write_headers(), json=changes)).status_code == 200

    async def swap(self, body: str) -> None:
        """As if a yes had been given to a script that does this: a card for it is never raised."""
        async with self.chat() as held:
            await self.write(held, "bad_rule", body, "It doesn't answer")
        async with self.plan.work.transaction() as session:
            there = "SELECT in_use FROM library_files WHERE path = 'library/scripts/bad_rule.py'"
            version = (await session.execute(text(there))).scalar_one()
            [was] = [each for each in await list_rules(session) if isinstance(each.parameters, OwnWordsRule)]
        said = OwnWordsRule(words=SAID, script="bad_rule", version=version)
        await self.plan.run(KeepOwnWords(parameters=said, strength=was.strength, was=was))


@pytest.fixture
def settings(migrated_database: ScratchDatabase, tmp_path: Path) -> JessSettings:
    root = data_folder(tmp_path / "dätä of")
    return migrated_database.settings().model_copy(update={"data": DataSettings(root=root)})


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[RulesDesk]:
    root = settings.data.root
    assert root is not None
    async with (
        planning_desk(settings, database, user_id, tmp_path) as plan,
        code_desk(settings, plan.work, plan.client, tmp_path, monkeypatch) as code,
        library_desk(code, root, monkeypatch) as library,
    ):
        made = RulesDesk(plan, library)
        run_program = own_answers.run_program

        async def counted(program: Program, **more: Any) -> Ended:  # noqa: ANN401
            made.ran.append(1)
            return await run_program(program, **more)

        monkeypatch.setattr(own_answers, "run_program", counted)
        monkeypatch.setattr(own_answers, "SECONDS", 2)
        # As the checks' (`library_desk`): without a user namespace, it counts all that this machine's user runs
        monkeypatch.setattr(own_answers, "LIMITS", replace(own_answers.LIMITS, processes=5000))
        yield made


async def only_friday_afternoon(desk: PlanningDesk) -> tuple[datetime, datetime]:
    """Taken until then, and again until Sunday."""
    desk.busy("Course", at(24, 0), at(25, 13))
    desk.busy("Trip", at(25, 17), at(27, 13))
    return at(25, 13), at(25, 17)


async def test_no_call_is_planned_on_friday_afternoons_once_you_said_yes(desk: RulesDesk) -> None:
    free = await only_friday_afternoon(desk.plan)
    await desk.plan.task("Call Marta", 60, mode="call")
    await desk.plan.replan()
    before = (await desk.plan.blocks())["Call Marta"]
    assert free[0] <= before[0] < free[1]

    proposed = await desk.propose()

    assert proposed.status == "done", proposed.content
    # The card alone changes nothing: no rule, and the plan as it was
    assert await desk.rules() == []
    await desk.plan.replan()
    assert (await desk.plan.blocks())["Call Marta"] == before
    beside = (await desk.card())["beside"]
    assert (beside["words"], beside["strength"], beside["applies_to"]["mode"]) == (SAID, "always", "call")
    friday = beside["week"][1]
    assert [(each["title"], each["against"]) for each in friday["planned"]] == [("Call Marta", True)]
    assert [datetime.fromisoformat(each["starts_at"]) for each in friday["ruled_out"]] == [at(25, 12)]
    assert [day["day"] for day in beside["week"] if day["ruled_out"]] == ["2026-12-25"]

    rule = await desk.say_yes()
    await desk.plan.replan()
    starts_at = (await desk.plan.blocks())["Call Marta"][0]
    assert starts_at >= at(27, 13)
    # Off, it holds nothing; the list keeps it
    await desk.change(rule, is_on=False)
    await desk.plan.task("Call Bruno", 60, mode="call")
    await desk.plan.replan()
    assert free[0] <= (await desk.plan.blocks())["Call Bruno"][0] < free[1]
    assert [each["is_on"] for each in await desk.rules()] == [False]


async def test_a_replan_with_nothing_new_for_the_rules_starts_no_run(desk: RulesDesk) -> None:
    await desk.plan.task("Call Marta", 60, mode="call")
    await desk.propose()
    await desk.say_yes()
    await desk.plan.replan()
    asked = len(desk.ran)

    await desk.plan.replan()
    await desk.plan.task("Outline", 60, mode="deep")
    await desk.plan.replan()
    assert len(desk.ran) == asked

    desk.plan.busy("Dentist", at(24, 14), at(24, 15))
    await desk.plan.replan()
    assert len(desk.ran) == asked + 1


@pytest.mark.parametrize("broken", BROKEN)
async def test_a_rule_that_does_not_answer_stops_nothing_but_its_replan(desk: RulesDesk, broken: str) -> None:
    await desk.plan.task("Call Marta", 60, mode="call")
    await desk.propose()
    rule = await desk.say_yes()
    await desk.plan.replan()
    before = await desk.plan.blocks()
    assert before
    body, why = BROKEN[broken]
    await desk.swap(body)
    await desk.change(rule, strength="when_possible")
    await desk.plan.task("Outline", 60, mode="deep")

    refused = (await desk.plan.replan()).model_dump(mode="json")

    said = refused["refusal"]
    assert (said["why"], said["rule"]["words"]) == ("rule_unanswered", SAID)
    assert why in said["detail"]
    assert "Marta" not in said["detail"]
    assert await desk.plan.blocks() == before
    # Without it, the next plan is made
    await desk.change(rule, is_on=False)
    await desk.plan.replan()
    assert "Outline" in await desk.plan.blocks()


async def test_no_card_for_a_rule_that_does_not_answer_nor_for_words_you_did_not_say(desk: RulesDesk) -> None:
    failed = await desk.propose('return "Fridays"', "broken_rule")
    assert failed.status != "done", failed.content
    other = await desk.propose(words="Never work on Mondays")
    assert other.status != "done", other.content
    async with desk.plan.work.transaction() as session:
        cards = "SELECT count(*) FROM decisions WHERE kind LIKE 'proposals.%'"
        assert (await session.execute(text(cards))).scalar_one() == 0


async def test_nothing_before_nine_is_a_rule_there_is_and_writes_no_script(desk: RulesDesk) -> None:
    before = desk.library.commits()
    early = {"kind": "no_go", "starts": "00:00", "ends": "09:00"}
    async with desk.chat("Nothing before 9") as held:
        proposed = await call_tool(held, "rules_propose_add", {"parameters": early, "strength": "always"})
    assert proposed.status == "done", proposed.content
    assert (await desk.card())["kind"] == "proposals.rule"
    assert (desk.ran, desk.library.commits()) == ([], before)


async def test_a_change_to_its_script_waits_for_another_yes(desk: RulesDesk) -> None:
    await desk.propose()
    rule = await desk.say_yes()
    changed = await desk.propose("return Answer()", "friday_calls_too", instead_of=rule["id"])
    assert changed.status == "done", changed.content
    assert await desk.rules() == [rule]
    assert (await desk.card())["beside"]["instead_of"] == SAID
    after = await desk.say_yes()
    assert after["id"] == rule["id"]
    assert after["parameters"]["version"] != rule["parameters"]["version"]
