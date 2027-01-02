"""
The table of runs (tech §1.3, §1.4), checked against the code. Its rows are in `tests/run_rows.py` and `tests/model_run_rows.py`.
"""

import json
import re
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy.exc import IntegrityError

from jess.commands import Actor, execute
from jess.commands.agreement.working import SaveWorking
from jess.commands.brain.paths import PageKind
from jess.commands.effects import doing
from jess.commands.runs.leases import HeldRun, RunKind
from jess.commands.tidying import tidying_run
from jess.db.database import Database
from jess.db.time_models import RUN_KINDS, TRIGGERS
from jess.jobs import AGENTS, Work, job_app
from jess.settings import DataSettings, JessSettings
from jess.tools.grants import grants_for
from jess.tools.in_scripts import for_scripts
from jess.tools.registry import SERVICE_ACTIONS, SERVICE_COMMANDS, TOOLS
from tests.brain_desk import data_folder
from tests.capture_desk import Capturing
from tests.conftest import ScratchDatabase, write_headers
from tests.fake_openrouter import Reply, calls
from tests.going_through_desk import Found, steps
from tests.mail_follow_desk import FOLLOW_UP, Following
from tests.mail_replies_desk import Replies, replies_desk
from tests.mail_sorting_desk import SortingMail, read, sorting_mail, to_do
from tests.meeting_notes_desk import Noting, notes
from tests.model_run_rows import AGENT_JOBS, MODEL_RUNS, TESTED_APART, ModelRun
from tests.offers_desk import offers, settled
from tests.routine_desk import EVERY_DAY, GREETING, built_in
from tests.run_rows import AGENT_RUNS, AUTO_REPLY, IN_SCRIPTS, OF_THEIR_OWN, WAY_OUT
from tests.sorting_desk import add, there
from tests.sorting_model import found, thing
from tests.source_desk import source_desk
from tests.tidying_desk import Tidying, same
from tests.writing_desk import send


def _values(listed: str) -> set[str]:
    return set(re.findall(r"'(\w+)'", listed))


def test_each_kind_of_run_has_a_row() -> None:
    assert _values(TRIGGERS) == AGENT_RUNS.keys()
    # A script's run has no tools of its own, which the database holds: it calls those of the run that started it
    assert _values(RUN_KINDS) == {"script", "model", "agent"} == set(RunKind)
    jobs = {name for name, job in job_app.tasks.items() if job.queue == AGENTS and not name.startswith("tests.")}
    assert jobs == {name for name, _ in MODEL_RUNS} | AGENT_JOBS
    assert {tool.name: tool.commands for tool in for_scripts()} == IN_SCRIPTS


@pytest.mark.parametrize("trigger", [*(name for name, tools in AGENT_RUNS.items() if tools is not None), *OF_THEIR_OWN])
def test_an_agents_run_gets_the_tools_and_the_way_out_of_its_row(trigger: str) -> None:
    row = (AGENT_RUNS | OF_THEIR_OWN)[trigger]
    assert row is not None
    commands = {name: each.commands for name, each in TOOLS.items()} | SERVICE_COMMANDS
    given = {name: commands[name] for name in grants_for(RunKind.AGENT, trigger)}
    assert given == row
    assert {name for name, commands in given.items() if "effects.request" in commands} == row.keys() & (
        (WAY_OUT | AUTO_REPLY).keys()
        | {"import_clean_up", "mail_write", "services_use", SERVICE_ACTIONS}
        | {"project_files_answer", "project_files_save_asking"}
    )


@pytest.fixture
def settings(migrated_database: ScratchDatabase, tmp_path: Path) -> JessSettings:
    return migrated_database.settings().model_copy(update={"data": DataSettings(root=data_folder(tmp_path / "brain"))})


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Capturing]:
    async with source_desk(settings, database, user_id, tmp_path, monkeypatch) as capturing:
        monkeypatch.setattr(tidying_run, "get_settings", lambda: capturing.settings)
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
    elif job == "work.look_run":
        desk.desk.outside.answers = [offers("compare plans")]
        await there(desk, "Pick a phone plan", tainted=words == "shared")
        async with desk.desk.database.transaction(user_id=desk.desk.user) as session:
            await settled(session)
        await desk.work()
    elif job == "routines.word_run":
        desk.desk.outside.answers = [calls("final_result", lines=["A quiet day"])]
        body = {"name": "Morning", "schedule": EVERY_DAY, "parts": [built_in(GREETING)]}
        made = (await desk.api.post("/api/routines", json=body, headers=write_headers())).json()["value"]
        path = f"/api/automations/routines/{made['runs_as']}/run-now"
        assert (await desk.api.post(path, headers=write_headers())).is_success
        await desk.work()
    elif job == "brain.tidy_run":
        await _tidy(desk, claimed=words == "shared")
    else:
        strict = {"line": 1, "rule": {"kind": "gap", "minutes": 15}}
        desk.desk.outside.answers = [calls("final_result", strict=[strict])]
        async with desk.desk.database.transaction(user_id=desk.desk.user) as session:
            command = SaveWorking(together="", judging="Always 15 minutes after a meeting.", base_revision_id=None)
            await execute(session, command, actor=Actor.YOU)
        await desk.work()


async def _tidy(desk: Capturing, *, claimed: bool) -> None:
    root = desk.settings.data.root
    assert root is not None
    tidying = Tidying(desk, root)
    how = "claimed:" if claimed else ""
    await tidying.page(PageKind.PERSON, "Marta", f"{how}Opens at nine")
    await tidying.page(PageKind.PERSON, "Marta Lind", "Opens at ten")
    await tidying.sunday(same)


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


@pytest.mark.parametrize(("job", "words"), [each for each in MODEL_RUNS if each[0] not in TESTED_APART])
async def test_a_models_run_has_no_tool_and_only_the_commands_of_its_row(
    desk: Capturing, asked: list[frozenset[str]], job: str, words: str
) -> None:
    await _start(desk, job, words)
    await _held_to(MODEL_RUNS[job, words], desk, asked)


async def test_so_do_the_reading_of_a_file_and_the_going_through_it(
    desk: Capturing, asked: list[frozenset[str]]
) -> None:
    desk.desk.outside.answers = [*steps(Found("The rate", "Tell Ada the rate"))]
    assert (await desk.send(b"The rate is 3%", "text/plain", "file", name="rates.txt")).is_success
    await desk.work()
    # One after the other
    rows = [MODEL_RUNS[job, "shared"] for job in ("sources.read_run", "sources.go_run")]
    assert frozenset().union(*asked) == rows[0].commands | rows[1].commands
    runs = (await desk.run("SELECT kind, grants, tainted, result FROM runs ORDER BY id")).all()
    assert [tuple(each) for each in runs] == [("model", [], True, "silent"), ("model", [], True, "deliver")]
    for request in desk.desk.outside.calls:
        assert _offered(request.content) == ["final_result"]


@pytest.fixture
async def replies(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Replies]:
    async with replies_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        yield desk


@pytest.fixture
async def mail(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[SortingMail]:
    async with sorting_mail(settings, database, user_id, tmp_path, monkeypatch, organize=True) as desk:
        yield desk


async def test_so_does_the_sorting_of_mail(mail: SortingMail, asked: list[frozenset[str]]) -> None:
    await mail.receive("The move")
    await mail.receive("Spring sale")
    await mail.receive("Lunch")
    settles = {"needs_user": True, "calls_for": ["meeting"]}
    agreed = calls("final_result", settled=True, title="Lunch", day="2099-01-05", time="12:00")
    await mail.wake(read(to_do("Book the van"), {"archive": True}, settles), agreed)
    assert len(await mail.cards("effects.approve")) == 1
    await _held_to(MODEL_RUNS["mail.sort_run", "shared"], mail, asked)


async def test_so_does_the_reading_of_what_you_sent(mail: SortingMail, asked: list[frozenset[str]]) -> None:
    send(mail, "ada@example.com", "The boxes are packed and wait in the hall.", days_ago=2)
    mail.models.answers = [calls("final_result", everywhere="Short sentences.")]
    assert (await mail.jess.write("/api/writing/interview")).is_success
    await mail.work()
    assert mail.models.answers == []
    await _held_to(MODEL_RUNS["writing.read_sent", "yours"], mail, asked)


async def test_so_do_the_notes_before_a_meeting(mail: SortingMail, asked: list[frozenset[str]]) -> None:
    noting = Noting(mail)
    await noting.meet("Kick-off", with_=("ada@example.com",))
    await noting.wake(notes(about=[("A kick-off", 0)]))
    await _held_to(MODEL_RUNS["calendar.notes_run", "shared"], mail, asked)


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


async def test_so_do_looking_at_what_you_sent_and_asking_again(
    mail: SortingMail, asked: list[frozenset[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    desk = Following(mail, monkeypatch)
    await desk.ask()
    assert frozenset().union(*asked) == MODEL_RUNS["mail.asks_run", "shared"].commands
    await desk.wake(FOLLOW_UP, days=8)
    # The account sends nothing, so its card is only a draft's
    assert len(await mail.cards("mail.draft")) == 1
    assert frozenset().union(*asked) <= MODEL_RUNS["mail.chase_run", "shared"].commands
    runs = (await mail.run("SELECT kind, grants, tainted, result FROM runs WHERE kind <> 'script' ORDER BY id")).all()
    assert [tuple(each) for each in runs] == [("model", [], True, "silent"), ("model", [], True, "deliver")]
    for request in mail.models.calls:
        assert _offered(request.content) == ["final_result"]


async def test_so_does_the_learning_from_what_you_changed(replies: Replies, asked: list[frozenset[str]]) -> None:
    models = replies.mail.models
    # The same change in three drafts is a line to offer
    for number in range(3):
        await replies.ask(f"Dear Ada, Monday the {number}th works. Kind regards")
        replies.edit(f"Ada, Monday the {number}th works. A.")
        await replies.follow()
        assert await replies.yes(await replies.card()) == "done"
        line = {"known": 1 if number else None, "line": "Sign with one letter"}
        models.answers = [calls("final_result", changes=[line])]
        await replies.follow()
        asked.clear()
        await replies.mail.work()
        assert models.answers == []
    assert frozenset().union(*asked) == MODEL_RUNS["mail.learn_run", "shared"].commands
    ran = await replies.mail.run("SELECT kind, grants, tainted, result FROM runs WHERE kind = 'model'")
    assert [tuple(each) for each in ran] == [("model", [], True, "silent")] * 3
    assert _offered(models.calls[-1].content) == ["final_result"]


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
