"""
The table of runs (tech §1.3, §1.4): what each kind of run that exists may use, run and send, checked against the code.

It is written out on purpose. A new kind of run, tool, command of a tool or way out fails here until its row says it.
"""

import json
import re
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy.exc import IntegrityError

from jess.commands import Actor, execute
from jess.commands.agreement.working import SaveWorking
from jess.commands.effects import doing
from jess.commands.runs.leases import HeldRun, RunKind
from jess.db.database import Database
from jess.db.time_models import RUN_KINDS, TRIGGERS
from jess.jobs import AGENTS, Work, job_app
from jess.settings import DataSettings, JessSettings
from jess.tools.grants import grants_for
from jess.tools.registry import TOOLS
from tests.brain_desk import data_folder
from tests.capture_desk import Capturing, capture_desk
from tests.conftest import write_headers
from tests.fake_openrouter import Reply, calls
from tests.mail_sorting_desk import SortingMail, read, sorting_mail, to_do
from tests.ritual_desk import EVERY_DAY, GREETING, built_in
from tests.sorting_desk import add, there
from tests.sorting_model import found, thing
from tests.writing_desk import send

# Each tool, with the commands it runs
READS = dict.fromkeys(
    (
        "brain_read",
        "brain_search",
        "calendar_read",
        "days_read",
        "items_read",
        "items_search",
        "labels_list",
        "people_find",
        "people_history",
        "plan_read",
        "rituals_read",
        "rules_read",
        "settings_read",
        "spaces_list",
    ),
    frozenset[str](),
)
ITEMS = {
    "items_bring_back": {"items.bring_back"},
    "items_change": {"items.change"},
    "items_complete": {"items.complete"},
    "items_create": {"items.create", "items.note_area", "items.set_people", "objectives.add"},
    "items_drop": {"items.drop"},
    "items_set_aside": {"items.set_aside"},
    "items_set_people": {"items.set_people"},
    "items_split": {"items.split"},
    "items_wait": {"items.wait"},
    "items_write_notes": {"items.save_body"},
    "labels_add_to_item": {"labels.add_to_item"},
    "labels_create": {"labels.create"},
    "labels_remove_from_item": {"labels.remove_from_item"},
    "labels_rename": {"labels.rename"},
}
ASKS = {
    "ask_user": {"decisions.raise"},
    "rules_propose_add": {"decisions.raise_approval"},
    "rules_propose_change": {"decisions.raise_approval"},
    "rules_propose_remove": {"decisions.raise_approval"},
    "settings_propose": {"decisions.raise_approval"},
}
# What Jess knows. Once a run read someone else's words, a correction, a deletion and the core facts are a card
BRAIN = {
    "brain_correct": {"brain.correct", "decisions.raise_approval"},
    "brain_forget": {"brain.forget", "decisions.raise_approval"},
    "brain_link": {"brain.link"},
    "brain_remember": {"brain.create_page", "brain.remember", "decisions.raise_approval", "people.start_page"},
}
# The way out of Jess: what these do is decided by the trust rules (`effects.request`)
WAY_OUT = dict.fromkeys(
    ("event_cancel", "event_change", "event_create", "event_move"),
    frozenset({"effects.request", "own_events.record", "own_events.record_told"}),
)
# Jess's own blocks, on its own calendar
PLAN = {
    "blocks_move": {"blocks.move"},
    "blocks_unpin": {"blocks.unpin"},
    "plan_next_week": {"plan.next_week"},
    "plan_replan": {"decisions.raise", "plan.close_cards", "plan.write"},
}
# When a person can be reached, asked with a card, and how often to be in touch: only as you say, in a chat or a ritual
OF_PEOPLE = {"people_keep_in_touch": {"people.keep_in_touch"}, "people_propose_hours": {"decisions.raise_approval"}}
# What runs by itself changes on your yes. Only a chat asks, and never one that is a part of a ritual
CHANGE_RITUALS = {"rituals_propose": {"decisions.raise_approval"}}
# Your mail, only in a chat: found, and written for you to approve. A message Jess can't send is a card
MAIL = {
    "mail_find": set[str](),
    "mail_write": {"decisions.raise", "effects.request"},
    "message_hand_off": {"decisions.raise"},
}
KEEP_IN_RITUAL = {"ritual_keep": {"rituals.keep"}}

# The interview about how you write: a question, and a card with the page's changes. Nothing else, not even to read
INTERVIEW = {"writing_ask": {"decisions.raise"}, "writing_propose": {"decisions.raise_approval"}}

type Tools = Mapping[str, set[str] | frozenset[str]]
SUB_RUN: Tools = READS | ITEMS
UNWATCHED: Tools = SUB_RUN | ASKS | BRAIN | WAY_OUT
# An agent's run, by what started it. `answer` goes on with the tools of the run that asked (test_background_agents.py)
AGENT_RUNS: dict[str, Tools | None] = {
    "chat": UNWATCHED | PLAN | OF_PEOPLE | CHANGE_RITUALS | MAIL,
    # A part of your own in a ritual, by itself or as a chat
    "ritual": UNWATCHED | PLAN | OF_PEOPLE | KEEP_IN_RITUAL,
    "wake": UNWATCHED,
    "test_fire": UNWATCHED,
    "background": UNWATCHED,
    "run": SUB_RUN,
    "answer": None,
}
# A chat's turn, by what the chat is for
CHATS_OF_THEIR_OWN: dict[str, Tools] = {"interview": INTERVIEW}


@dataclass(frozen=True)
class ModelRun:
    """One typed answer of a model: no tool, no way out, and the commands its code runs with the answer."""

    commands: frozenset[str]
    tainted: bool = False


MODEL_RUNS = {
    ("captures.sort_run", "yours"): ModelRun(frozenset({"captures.sort"})),
    # The reader (tech §1.3): private data beside someone else's words
    ("captures.sort_run", "shared"): ModelRun(frozenset({"captures.propose"}), tainted=True),
    ("items.split_run", "yours"): ModelRun(frozenset({"items.split"})),
    ("agreement.read_strict", "yours"): ModelRun(frozenset({"decisions.raise"})),
    # A ritual's first lines, from its rows
    ("rituals.word_run", "yours"): ModelRun(frozenset()),
    # Your sent emails: what it saw is for the interview, never for the page
    ("writing.read_sent", "yours"): ModelRun(frozenset()),
    # The reader again: what it files away is decided by the trust rules
    ("mail.sort_run", "shared"): ModelRun(frozenset({"mail.propose", "effects.request"}), tainted=True),
    # A reply you allowed: whether it is sent is decided by the trust rules, and the card of a draft sends nothing
    ("mail.write_run", "shared"): ModelRun(frozenset({"effects.request", "decisions.raise"}), tainted=True),
    # What you changed in a draft: a line to offer for your page
    ("mail.learn_run", "shared"): ModelRun(frozenset({"decisions.raise"}), tainted=True),
}


# Those that need a mailbox
OF_MAIL = {"mail.sort_run", "mail.write_run", "mail.learn_run", "writing.read_sent"}
# Agents' runs whose job isn't a routine's or a chat's own: their tools are those of the `ritual` row
AGENT_JOBS = {"rituals.part_run"}


def _values(listed: str) -> set[str]:
    return set(re.findall(r"'(\w+)'", listed))


def test_each_kind_of_run_has_a_row() -> None:
    assert _values(TRIGGERS) == AGENT_RUNS.keys()
    # A script's run has no tools, which the database holds
    assert _values(RUN_KINDS) == {"script", "model", "agent"} == set(RunKind)
    jobs = {name for name, job in job_app.tasks.items() if job.queue == AGENTS and not name.startswith("tests.")}
    assert jobs == {name for name, _ in MODEL_RUNS} | AGENT_JOBS


@pytest.mark.parametrize("trigger", [*(name for name, tools in AGENT_RUNS.items() if tools is not None), "interview"])
def test_an_agents_run_gets_the_tools_and_the_way_out_of_its_row(trigger: str) -> None:
    row = (AGENT_RUNS | CHATS_OF_THEIR_OWN)[trigger]
    assert row is not None
    given = {name: TOOLS[name].commands for name in grants_for(RunKind.AGENT, trigger)}
    assert given == row
    assert {name for name, commands in given.items() if "effects.request" in commands} == row.keys() & (
        WAY_OUT.keys() | {"mail_write"}
    )


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Capturing]:
    async with capture_desk(settings, database, user_id, tmp_path, monkeypatch) as capturing:
        yield capturing


async def _start(desk: Capturing, job: str, words: str) -> None:
    """Have the job run to its end, its command included."""
    if job == "captures.sort_run":
        await add(
            desk, "Paint the fence", found(thing("Paint the fence")), source="shared" if words == "shared" else "typed"
        )
    elif job == "items.split_run":
        item = await there(desk, "Paint the house", estimate_min=600)
        desk.desk.outside.answers = [_steps()]
        assert (await desk.api.post(f"/api/items/{item}/split", headers=write_headers())).is_success
        await desk.work()
    elif job == "rituals.word_run":
        desk.desk.outside.answers = [calls("final_result", lines=["A quiet day"])]
        body = {"name": "Morning", "schedule": EVERY_DAY, "parts": [built_in(GREETING)]}
        made = (await desk.api.post("/api/rituals", json=body, headers=write_headers())).json()["value"]
        path = f"/api/automations/routines/{made['routine']}/run-now"
        assert (await desk.api.post(path, headers=write_headers())).is_success
        await desk.work()
    else:
        strict = {"line": 1, "rule": {"kind": "gap", "minutes": 15}}
        desk.desk.outside.answers = [calls("final_result", strict=[strict])]
        async with desk.desk.database.transaction(user_id=desk.desk.user) as session:
            command = SaveWorking(together="", judging="Always 15 minutes after a meeting.", base_revision_id=None)
            await execute(session, command, actor=Actor.YOU)
        await desk.work()


def _steps() -> Reply:
    titles = ("Buy the paint", "Paint the walls")
    return calls("final_result", steps=[{"title": each, "estimate_min": 60, "after": []} for each in titles])


@pytest.fixture
def asked(monkeypatch: pytest.MonkeyPatch) -> list[frozenset[str]]:
    """The commands each transaction of a run asked for."""
    asked, work = [], HeldRun.work

    def noted(held: HeldRun, commands: frozenset[str] = frozenset()) -> Work:
        asked.append(commands)
        return work(held, commands)

    monkeypatch.setattr(HeldRun, "work", noted)
    return asked


async def _held_to(row: ModelRun, desk: Capturing | SortingMail, asked: list[frozenset[str]]) -> None:
    assert frozenset().union(*asked) == row.commands
    runs = (await desk.run("SELECT kind, grants, tainted, result FROM runs WHERE kind <> 'script'")).all()
    assert [tuple(each) for each in runs] == [("model", [], row.tainted, runs[0].result)]
    assert runs[0].result != "failed"
    models = desk.models if isinstance(desk, SortingMail) else desk.desk.outside
    for request in models.calls:
        assert _offered(request.content) == ["final_result"]


@pytest.mark.parametrize(("job", "words"), [each for each in MODEL_RUNS if each[0] not in OF_MAIL])
async def test_a_models_run_has_no_tool_and_only_the_commands_of_its_row(
    desk: Capturing, asked: list[frozenset[str]], job: str, words: str
) -> None:
    await _start(desk, job, words)
    await _held_to(MODEL_RUNS[job, words], desk, asked)


@pytest.fixture
async def mail(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[SortingMail]:
    kept = settings.model_copy(update={"data": DataSettings(root=data_folder(tmp_path))})
    async with sorting_mail(kept, database, user_id, tmp_path, monkeypatch, organize=True) as desk:
        yield desk


async def test_so_does_the_sorting_of_mail(mail: SortingMail, asked: list[frozenset[str]]) -> None:
    await mail.receive("The move")
    await mail.receive("Spring sale")
    await mail.wake(read(to_do("Book the van"), {"archive": True}))
    assert len(await mail.cards("effects.approve")) == 1
    await _held_to(MODEL_RUNS["mail.sort_run", "shared"], mail, asked)


async def test_so_does_the_reading_of_what_you_sent(mail: SortingMail, asked: list[frozenset[str]]) -> None:
    send(mail, "ada@example.com", "The boxes are packed and wait in the hall.", days_ago=2)
    mail.models.answers = [calls("final_result", everywhere="Short sentences.")]
    assert (await mail.jess.write("/api/writing/interview")).is_success
    await mail.work()
    assert mail.models.answers == []
    await _held_to(MODEL_RUNS["writing.read_sent", "yours"], mail, asked)


async def _reply_drafted(mail: SortingMail) -> None:
    """You allow the reply, and the run writes it."""
    await mail.receive("The floor", "Can you come on Monday?")
    await mail.wake(read({"needs_user": True, "calls_for": ["reply"]}))
    (card,) = await mail.cards("effects.approve")
    await mail.answer(card, approved=True)
    mail.models.answers = [calls("final_result", subject="", text="Monday works.", to_everyone=False)]


async def test_so_does_the_writing_of_a_reply(
    mail: SortingMail, asked: list[frozenset[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(doing, "SecretsClient", lambda _: mail.jess.secrets)
    await _reply_drafted(mail)
    asked.clear()
    await mail.work()
    # The account sends nothing, so its card is only a draft's
    assert len(await mail.cards("mail.draft")) == 1
    row = MODEL_RUNS["mail.write_run", "shared"]
    assert frozenset().union(*asked) <= row.commands
    runs = (await mail.run("SELECT kind, grants, tainted, result FROM runs WHERE kind <> 'script' ORDER BY id")).all()
    assert tuple(runs[-1]) == ("model", [], row.tainted, "deliver")
    assert _offered(mail.models.calls[-1].content) == ["final_result"]


def _offered(content: bytes) -> list[str]:
    body: dict[str, Any] = json.loads(content)
    return [each["function"]["name"] for each in body.get("tools", [])]


async def test_a_scripts_run_is_given_no_tool(desk: Capturing) -> None:
    with pytest.raises(IntegrityError, match="ck_runs_script"):
        await desk.run(
            "INSERT INTO runs (id, user_id, kind, trigger, routine, status, job_id, change_set_id, grants)"
            " VALUES (uuidv7(), :user, 'script', 'test_fire', 'tests.script', 'running', 1, uuidv7(), '{items_read}')",
            user=desk.desk.user,
        )
