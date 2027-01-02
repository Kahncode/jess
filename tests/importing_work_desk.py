"""An import of what ran by itself elsewhere: a reader of its jobs, scripts and skills, and a writer of new ones."""

import json
import re
from collections.abc import AsyncIterator, Callable, Collection, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx2
import pytest

from jess.commands import Actor, execute
from jess.commands.importing import making, writing_run
from jess.commands.library import changing
from jess.commands.library.recorded import settle
from jess.commands.runs.registry import Outcome, RunResult
from jess.commands.runs.routines import TurnOnRoutine
from jess.commands.runs.running import record_outcome
from jess.commands.runs.starting import start_run
from jess.db.database import Database
from jess.library import tree
from jess.library.bench import Bench
from jess.library.checks import Checked, Described
from jess.settings import JessSettings
from tests.fake_openrouter import Reply, calls
from tests.importing_desk import MARKS, GoingThrough, going_through, numbered
from tests.skill_desk import EXAMPLE, PASSES, answers, skill

READS_WORK, MISSING = "# The tools a script may use", "What it was to do:"
WRITES = re.compile(r"Write the (script|skill) (\S+)\. What it does")
# A library that holds it doesn't pass the stand-in for the checks
FAILS = "# This one fails its checks\n"
OLD_FETCH = """import requests

def fetch_the_old_way(account):
    answer = requests.get("https://bills.example.com/" + account)
    return [line for line in answer.text.splitlines() if line]

print(fetch_the_old_way("house"))
"""
OLD_SUMS = """total_of_everything = 0
for amount_as_text in open("/home/old/amounts.txt"):
    total_of_everything += float(amount_as_text)
print("The old total is", total_of_everything)
"""
OLD_SKILL = "# Bills\n\nWrite the bills as a list, the dearest first.\n\nSay which one is late.\n"
JOBS = "réglages/jobs.json"
FETCH, SUMS, SKILL = "my scripts/fetch é.py", "my scripts/sums.py", "skills/bills/SKILL.md"


def jobs(*named: str, when: str = "08:00") -> bytes:
    """A list of jobs, as the old assistant kept them."""
    return json.dumps([{"id": each, "name": each, "at": when, "runs": "fetch, sums, bills"} for each in named]).encode()


DUMP = {JOBS: jobs("Bills"), FETCH: OLD_FETCH.encode(), SUMS: OLD_SUMS.encode(), SKILL: OLD_SKILL.encode()}
WHOLE = {("réglages/", "my scripts/", "skills/"): "work"}


def script(name: str, more: str = "") -> dict[str, str]:
    code = f'"""Does {name}."""\n\nfrom pydantic import BaseModel\n\n\nclass Given(BaseModel):\n    day: str = ""\n\n\n'
    code += "class Answer(BaseModel):\n    said: str\n\n\ndef run(given: Given) -> Answer:\n    return Answer(said=given.day)\n"
    tests = f'"""Its tests."""\n\nfrom library.scripts.{name} import Given, run\n\n\ndef test_runs() -> None:\n'
    return {"code": code + more, "tests": tests + '    assert run(Given(day="Monday")).said == "Monday"\n'}


def said(becomes: str, of: list[int], does: str = "Looks after the bills", **given: Any) -> dict[str, Any]:  # noqa: ANN401
    return {"becomes": becomes, "of": of, "does": does, "why": "It is still wanted"} | given


def bills(at: Mapping[str, int]) -> list[dict[str, Any]]:
    """The job, its two scripts and its skill."""
    parts = [
        {"type": "script", "script": "fetch_bills"},
        {"type": "script", "script": "add_up_bills"},
        {"type": "skill", "skill": "bills"},
    ]
    schedule = {"kind": "at_time", "at": "08:00", "days": [0, 3]}
    return [
        said("routine", [at[JOBS]], "Shows what is to pay", name="Bills", schedule=schedule, parts=parts),
        said("script", [at[FETCH]], "Gets the bills", name="fetch_bills"),
        said("script", [at[SUMS]], "Adds them up", name="add_up_bills"),
        said("skill", [at[SKILL]], "Writes them as a list", name="bills"),
    ]


@dataclass
class WorkDesk:
    going: GoingThrough
    data: Path
    # By the number of each text's path: what each thing becomes
    reads: Callable[[Mapping[str, int]], list[dict[str, Any]]] = bills
    # By the name of a script: what is written, in place of one that passes
    writes: dict[str, dict[str, str]] = field(default_factory=dict)
    # What each run was told, the name of each thing written, and each library that was checked
    read: list[str] = field(default_factory=list)
    told: list[str] = field(default_factory=list)
    written: list[str] = field(default_factory=list)
    checked: list[tree.Tree] = field(default_factory=list)

    def answer(self, told: str) -> Reply | None:
        if READS_WORK in told:
            self.read.append(told)
            at = {path: number for number, path in numbered(told)}
            return calls("final_result", things=self.reads(at))
        if asked := WRITES.search(told):
            self.told.append(told)
            kind, name = asked.groups()
            self.written.append(name)
            if kind == "skill":
                text = skill("List what is to pay, the late ones first.", name=name)
                return self._written(name, {"text": text, "example": EXAMPLE})
            return self._written(name, script(name))
        if MISSING in told:
            return calls("final_result", missing="A way to see the bills without signing in")
        if "We chose the blue one" in told:
            return answers(PASSES)
        return None

    def _written(self, name: str, passes: dict[str, str]) -> Reply:
        given: dict[str, Any] = self.writes.get(name, passes)
        return calls("final_result", **given)

    async def start(self, files: Mapping[str, bytes] = DUMP, source: str = "Old assistant") -> str:
        return await self.going.start(dict(files), source)

    async def keep(self, *, yes: bool = True) -> str:
        """Your answer to the one card there is."""
        (card,) = await self.going.cards()
        return await self.going.answer(card, yes=yes)

    async def things(self, number: int = 0) -> list[dict[str, Any]]:
        return (await self.going.part((await self.going.cards())[number]))["things"]

    async def routines(self) -> dict[str, dict[str, Any]]:
        return {each["name"]: each for each in await self.going.get("/api/routines") if each["shipped"] is None}

    async def try_it(self, routine: Mapping[str, Any]) -> httpx2.Response:
        return await self.going.write("POST", f"/api/automations/routines/{routine['runs_as']}/run-now", {})

    async def turn_on(self, routine: Mapping[str, Any]) -> None:
        desk = self.going.importing.desk.desk
        async with desk.database.transaction(user_id=desk.user) as session:
            # As a try that worked
            run_id = await start_run(session, routine["runs_as"], "test_fire")
            await record_outcome(session, run_id, Outcome(result=RunResult.SILENT))
            await execute(session, TurnOnRoutine(name=routine["runs_as"], run_id=run_id), actor=Actor.YOU)

    async def makings(self) -> dict[str, str]:
        query = (
            "SELECT t.becomes->>'name' AS name, m.state FROM import_makings m JOIN import_things t ON t.id = m.thing_id"
        )
        return {each.name: each.state for each in await self.run(query)}

    async def library(self) -> tree.Tree:
        desk = self.going.importing.desk.desk
        async with desk.database.transaction(user_id=desk.user) as session:
            return (await settle(session)).in_use

    async def run(self, query: str, **values: object) -> Any:  # noqa: ANN401 - its rows
        return await self.going.importing.desk.run(query, **values)

    def calls(self) -> str:
        """All that a model was ever sent, without the marks."""
        return MARKS.sub("", "\n".join(each.content.decode() for each in self.going.models.calls))


@asynccontextmanager
async def work_desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[WorkDesk]:
    """`settings`: with a data folder, for the library."""
    assert settings.data.root is not None
    async with going_through(settings, database, user_id, tmp_path, monkeypatch) as going:
        desk = WorkDesk(going, settings.data.root)
        going.other, going.parts = desk.answer, dict(WHOLE)

        async def stand_in(
            bench: Bench,  # noqa: ARG001
            files: tree.Tree,
            changed: Collection[str],
            packages: Mapping[str, bytes],  # noqa: ARG001
            *,
            tidy: bool = False,  # noqa: ARG001
        ) -> Checked:
            desk.checked.append(files)
            problems = tuple(path for path, content in files.items() if FAILS.encode() in content)
            described = Described(takes={"properties": {}}, gives={"properties": {"said": {}}})
            return Checked(files, problems, {path: described for path in changed if tree.is_script(path)})

        monkeypatch.setattr(changing, "check", stand_in)
        for each in (making, writing_run):
            monkeypatch.setattr(each, "get_settings", lambda: going.importing.desk.settings)
        yield desk
