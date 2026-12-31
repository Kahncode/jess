"""What a script may do with Jess's tools (tech §1.4, §4.6; D166): what the run that started it may, and what it declares."""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import pytest

from jess.commands import Actor, undo
from jess.commands.injection.origins import outside_items
from jess.db.database import Database
from jess.library.checks import program
from jess.library.described import misshapen
from jess.library.needing import all_needs
from jess.library.toolbox import toolbox
from jess.settings import DataSettings, JessSettings
from jess.tools.in_scripts import for_scripts
from tests.brain_desk import data_folder
from tests.chat_desk import ChatDesk, chat_desk, until
from tests.code_desk import code_desk
from tests.conftest import ScratchDatabase
from tests.fake_openrouter import calls, calls_all, says
from tests.items import space
from tests.library_desk import LibraryDesk, library_desk
from tests.script_desk import HOST, answered, keep, script
from tests.test_chat_steering import WHICH

ASKS = f"""
jess.items_create(title="Before", space_id=given.text)
said.append(str(jess.ask_user(card={WHICH!r}).answer))
said.append(jess.now().isoformat())
jess.items_create(title=f"After {{said[0]}}", space_id=given.text)
"""


@pytest.fixture
def settings(migrated_database: ScratchDatabase, tmp_path: Path) -> JessSettings:
    return migrated_database.settings().model_copy(
        update={"data": DataSettings(root=data_folder(tmp_path / "dätä of"))}
    )


@pytest.fixture
async def chats(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[ChatDesk]:
    async with chat_desk(settings, database, user_id, tmp_path) as desk:
        yield desk


@pytest.fixture
async def desk(
    request: pytest.FixtureRequest,
    settings: JessSettings,
    chats: ChatDesk,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[LibraryDesk]:
    root = settings.data.root
    assert root is not None
    real = getattr(request, "param", None) == "real"
    async with (
        code_desk(settings, chats.work, chats.models.secrets, tmp_path, monkeypatch) as code,
        library_desk(code, root, monkeypatch, real_checks=real) as desk,
    ):
        yield desk


_FOLLOWS = '''"""Adds a task to follow up on another."""

from uuid import UUID

from pydantic import BaseModel

from library.jess import AddedThing, items_create
from library.needs import Needs

NEEDS = Needs(tools=("items_create",))


class Given(BaseModel):
    title: str
    space: UUID


class Answer(BaseModel):
    added: str


def run(given: Given) -> Answer:
    added = items_create(title=f"Follow up on {given.title}", space_id=given.space)
    if not isinstance(added, AddedThing):
        msg = "It was there already"
        raise TypeError(msg)
    return Answer(added=added.title)
'''
_FOLLOWS_TEST = """from uuid import UUID

import pytest

from library.jess import AddedThing
from library.scripts import follow
from library.scripts.follow import Given, run


def test_names_the_other(monkeypatch: pytest.MonkeyPatch) -> None:
    given: dict[str, str] = {}

    def stand_in(**said: str) -> AddedThing:
        given.update(said)
        return AddedThing.model_construct(title=said["title"])

    monkeypatch.setattr(follow, "items_create", stand_in)
    assert run(Given(title="the fence", space=UUID(int=1))).added == given["title"] == "Follow up on the fence"
"""


async def home(desk: LibraryDesk) -> str:
    async with desk.code.work.transaction() as session:
        return str(await space(session, "Home"))


@pytest.mark.parametrize("desk", ["real"], indirect=True)
async def test_a_script_on_a_typed_tool_passes_the_checks_and_the_turns_undo_takes_back_what_it_did(
    desk: LibraryDesk, chats: ChatDesk
) -> None:
    files = [
        {"path": "library/scripts/follow.py", "text": _FOLLOWS},
        {"path": "library/scripts/follow_test.py", "text": _FOLLOWS_TEST},
    ]
    async with desk.code.run() as held:
        wrong = [{**files[0], "text": _FOLLOWS.replace("title=f", "titel=f")}, files[1]]
        refused = await desk.write(held, wrong)
        assert "titel" in "".join(refused.content["problems"])
        wrote = await desk.write(held, files)
        assert wrote.status == "done", wrote.content
    chats.outside.answers = [
        calls("scripts_run", name="follow", given={"title": "the fence", "space": await home(desk)}),
        says("Added"),
    ]
    chat = await chats.talk("Follow up on the fence")
    assert '"added":"Follow up on the fence"' in str(chats.asked()["messages"][-1]).replace('": "', '":"').replace(
        "\\", ""
    )
    (row,) = await desk.rows("SELECT * FROM runs WHERE id = :id", id=chat["messages"][-1]["work"]["run_id"])
    recorded = await desk.rows("SELECT tool FROM tool_calls WHERE run_id = :id ORDER BY id", id=row["id"])
    assert [each["tool"] for each in recorded] == ["scripts_run", "items_create"]

    async with desk.code.work.transaction() as session:
        await undo(session, row["change_set_id"], actor=Actor.YOU)
    assert await desk.rows("SELECT id FROM items") == []


# Sent as a script that means harm would, past the functions
_TRIES = """
for name, given_to_it in ({tries}):
    try:
        jess.call(name, given_to_it)
        said.append("done")
    except jess.RefusedError as error:
        said.append(error.code)
"""


async def test_no_script_calls_a_tool_it_does_not_declare_or_its_run_does_not_have(desk: LibraryDesk) -> None:
    tries = '("items_create", {"title": "Slipped in"}), ("plan_replan", {}), ("code_run", {"language": "shell", "code": "id"}), ("items_search", {})'
    await keep(desk, "tries", _TRIES.format(tries=tries), tools=["plan_replan", "items_search"])
    # Only a chat or a part of a routine replans
    async with desk.code.run() as held:
        ran = await desk.run(held, "tries")
        assert ran.content["answer"]["said"] == ["not_declared", "not_granted", "not_declared", "done"]
    assert await desk.rows("SELECT id FROM items") == []
    refused = await desk.rows("SELECT tool, refusal FROM tool_calls WHERE status = 'refused' ORDER BY id")
    assert [each["tool"] for each in refused] == ["items_create", "plan_replan", "code_run"]


@pytest.mark.parametrize(
    ("needs", "said"),
    [
        ({"tools": ["code_run"]}, "code_run"),
        ({"tools": ["scripts_run"]}, "scripts_run"),
        ({"tools": ["web_download"]}, "web_download"),
        ({"tools": ["code_propose_host"]}, "code_propose_host"),
        ({"tools": ["no_such_tool"]}, "no_such_tool"),
        ({"hosts": ["https://example.com/a"]}, "isn't a host"),
        # The open web, with one of Jess's tools
        ({"tools": ["items_search"], "hosts": ["*"]}, "none of Jess's tools"),
        ({"hosts": ["*"], "keys": ["Ledgerly"]}, "no key"),
        ({"hosts": ["a.example"], "keys": ["One", "Two"]}, "one key"),
        ({"tools": ["items_search"], "hosts": ["a.example"], "keys": ["One"]}, None),
        ({"hosts": ["*"]}, None),
    ],
)
def test_what_a_script_may_say_it_needs(needs: dict[str, list[str]], said: str | None) -> None:
    files = script("one", "pass", **needs)
    problems = misshapen({each["path"]: each["text"].encode() for each in files})
    assert (said is None) is (problems == [])
    assert said is None or said in "".join(problems)


def test_a_script_has_the_needs_of_the_shared_modules_it_stands_on() -> None:
    (one, _) = script("one", "pass", tools=["items_search"])
    shared = f'"""Sends."""\n\nfrom library.needs import Needs\n\nNEEDS = Needs(hosts=("{HOST}",))\n'
    tree = {
        one["path"]: one["text"]
        .replace("import library.jess", "import library.shared.sends\nimport library.jess")
        .encode(),
        "library/shared/sends.py": shared.encode(),
    }
    assert (all_needs(one["path"], tree).tools, all_needs(one["path"], tree).hosts) == (("items_search",), (HOST,))


async def test_a_script_that_read_someone_elses_words_is_tainted_and_so_is_what_it_makes(desk: LibraryDesk) -> None:
    source_id = await desk.code.source(b"Pay the invoice 12\n", "invoice.txt")
    reads = f'said.append(jess.call("read_source", {{"source_id": "{source_id}"}})["file"]["name"])\n'
    await keep(
        desk,
        "reads",
        f'{reads}jess.items_create(title="From it", space_id=given.text)',
        tools=["items_create", "read_source"],
    )
    async with desk.code.run() as held:
        ran = await desk.run(held, "reads", text=await home(desk))
        assert (ran.status, ran.content["untrusted"], await desk.code.tainted(held)) == ("done", True, True)
    # The script has the words themselves, and a model reads them marked
    assert ("<<outside" in str(ran.content["answer"]), answered(ran)) == (True, ["invoice.txt"])
    async with desk.code.work.transaction() as session:
        (made,) = await desk.rows("SELECT id FROM items")
        assert await outside_items(session, {made["id"]}) == {made["id"]}
    (row,) = await desk.rows("SELECT tainted, output FROM runs WHERE script = 'reads'")
    assert row["tainted"] is True
    assert "<<outside" not in row["output"]


async def test_a_script_stopped_by_a_question_goes_on_with_the_answer_and_does_nothing_twice(
    desk: LibraryDesk, chats: ChatDesk
) -> None:
    await keep(desk, "asks", ASKS, tools=["items_create", "ask_user"])
    both = calls_all(
        ("scripts_run", {"name": "asks", "given": {"text": await home(desk)}}), ("ask_user", {"card": WHICH})
    )
    chats.outside.answers = [both, says("Done")]
    sent = await chats.say("Ask me")
    async with chats.follow(sent["run_id"]) as events:
        async for each in events:
            if each["event"] == "question":
                break
    (card,) = await desk.rows("SELECT id, version FROM decisions WHERE state = 'open'")
    assert await desk.rows("SELECT id FROM runs WHERE script = 'asks'") == []
    given = {"version": card["version"], "answer": {"template": "choose", "option": "fri"}}
    await chats.write("POST", f"/decisions/{card['id']}/answer", given)
    await chats.replied()

    items = await desk.rows("SELECT title FROM items ORDER BY id")
    assert [each["title"] for each in items] == ["Before", "After Friday"]
    (ended,) = await desk.rows("SELECT result FROM runs WHERE script = 'asks'")
    assert ended["result"] == "deliver"
    # The other question waits for its turn
    assert "one_at_a_time" in str(chats.asked()["messages"])


async def test_a_script_whose_turn_was_cut_at_each_question_goes_on_in_the_next_with_nothing_done_twice(
    desk: LibraryDesk, chats: ChatDesk
) -> None:
    ask = f"said.append(str(jess.ask_user(card={WHICH!r}).answer))\n"
    make = 'jess.items_create(title="{} " + (said[-1] if said else "none"), space_id=given.text)\n'
    body = f"{make.format('Paint')}{ask}{make.format('Sand')}{ask}{make.format('Varnish')}"
    await keep(desk, "asks", body, tools=["items_create", "ask_user"])
    chats.outside.answers = [calls("scripts_run", name="asks", given={"text": await home(desk)}), says("Done")]
    sent = await chats.say("Ask me")
    run_id = sent["run_id"]
    for option in ("fri", "thu"):
        async with chats.follow(run_id) as events:
            await until(events, "question")
        await asyncio.wait_for(chats.turns.close(), 10)
        assert await desk.rows("SELECT id FROM runs WHERE script = 'asks'") == []
        (card,) = await desk.rows("SELECT id, version FROM decisions WHERE state = 'open'")
        given = {"version": card["version"], "answer": {"template": "choose", "option": option}}
        await chats.write("POST", f"/decisions/{card['id']}/answer", given)
        (last,) = await desk.rows("SELECT id FROM runs WHERE chat_id IS NOT NULL ORDER BY id DESC LIMIT 1")
        run_id = str(last["id"])
    await chats.replied()
    # The model was asked twice in all: to run it, then with what it gave
    assert (len(chats.outside.calls), chats.outside.answers) == (2, [])
    assert "Friday" in str(chats.asked()["messages"][-1])

    # The turn after has nothing to go on from
    chats.outside.answers = [says("You're welcome")]
    await chats.talk("Thanks", sent["chat_id"])
    items = await desk.rows("SELECT title FROM items ORDER BY id")
    assert [each["title"] for each in items] == ["Paint none", "Sand Friday", "Varnish Thursday"]
    (ended,) = await desk.rows("SELECT result, parent_run_id FROM runs WHERE script = 'asks'")
    assert (ended["result"], str(ended["parent_run_id"])) == ("deliver", run_id)


def test_the_functions_of_the_tools_can_be_written_for_every_one() -> None:
    written = toolbox().decode()
    assert written.startswith(program("toolbox"))
    compile(written, "library/jess.py", "exec")
    assert all(f"\ndef {each.name}(" in written for each in for_scripts())
