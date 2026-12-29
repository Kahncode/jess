"""The services scripts reach (D167): with any of Jess's tools, only those you allowed, asked once each with one card."""

from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import pytest

from jess.commands.library.services import KeyForHostError, TakeBackHost
from jess.commands.secrets.client import SecretsClient
from jess.db.database import Database
from jess.jobs import Work
from jess.outside.markers import unmarked
from jess.settings import DataSettings, JessSettings
from jess.tools.executor import call_tool
from shared.egress_contract import Egress, StartEgress
from tests.brain_desk import data_folder
from tests.code_desk import code_desk
from tests.conftest import ScratchDatabase
from tests.library_desk import LibraryDesk, library_desk
from tests.model_desk import model_desk
from tests.script_desk import HOST, allow, answer, answered, cards, keep, save_key, you
from tests.test_chat_steering import WHICH

STANDS_FOR_IT = f"jess-placeholder-{'0' * 32}"


@pytest.fixture
def settings(migrated_database: ScratchDatabase, tmp_path: Path) -> JessSettings:
    return migrated_database.settings().model_copy(
        update={"data": DataSettings(root=data_folder(tmp_path / "dätä of"))}
    )


@pytest.fixture
async def desk(
    settings: JessSettings,
    database: Database,
    user_id: UUID,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[LibraryDesk]:
    root = settings.data.root
    assert root is not None
    async with (
        model_desk(database, user_id, tmp_path) as models,
        code_desk(settings, Work(database, user_id), models.secrets, tmp_path, monkeypatch) as code,
        library_desk(code, root, monkeypatch) as desk,
    ):
        yield desk


@pytest.fixture
def asked(monkeypatch: pytest.MonkeyPatch) -> list[StartEgress]:
    """What `secrets` was asked to let programs reach."""
    asked: list[StartEgress] = []

    async def start(_: SecretsClient, wanted: StartEgress) -> Egress:
        asked.append(wanted)
        return Egress(token="a-token", placeholders={each.secret_id: STANDS_FOR_IT for each in wanted.keys})  # noqa: S106 - invented

    monkeypatch.setattr(SecretsClient, "start_egress", start)
    return asked


async def test_a_script_with_a_tool_waits_for_each_host_until_you_allow_it(
    desk: LibraryDesk, asked: list[StartEgress]
) -> None:
    wrote = await keep(desk, "file_invoices", 'said.append("ran")', tools=["mail_find", "items_search"], hosts=[HOST])
    assert wrote["hosts"] == {"file_invoices": [HOST]}
    # One card for the host, for all scripts
    await keep(desk, "compare", 'said.append("ran")', tools=["items_search"], hosts=[HOST])
    (card,) = await cards(desk)
    lines = {name: card["facts"][name] for name in ("Service", "Wanted by", "It reads", "Key")}
    assert lines == {
        "Service": HOST,
        "Wanted by": "File invoices, a new script",
        "It reads": "Your mail, your tasks, the files of its task",
        "Key": "None saved",
    }
    for trigger in ("background", "run"):
        async with desk.code.run(trigger=trigger) as held:
            refused = await desk.run(held, "file_invoices")
        assert (refused.status, refused.content["error"], refused.content["hosts"]) == (
            "refused",
            "waits_for_host",
            [HOST],
        )
    assert (asked, len(await cards(desk))) == ([], 1)

    await answer(desk, str(card["id"]), yes=True)
    async with desk.code.run() as held:
        found = (await call_tool(held, "scripts_find", {"words": "invoices"})).content["modules"][0]
        assert found["waits_for"] == []
        assert answered(await desk.run(held, "file_invoices")) == ["ran"]
        # What it read there is someone else's
        assert await desk.code.tainted(held)
    assert [(each.reach, each.hosts, each.jess_tools) for each in asked] == [("named", [HOST], True)]

    assert await you(desk, TakeBackHost(host=HOST)) == ["compare", "file_invoices"]
    async with desk.code.run() as held:
        assert (await desk.run(held, "file_invoices")).content["error"] == "waits_for_host"


async def test_a_script_whose_host_was_taken_back_while_it_asked_ends_and_another_may_ask(
    desk: LibraryDesk, asked: list[StartEgress]
) -> None:
    await allow(desk)
    ask = f"jess.ask_user(card={WHICH!r})"
    await keep(desk, "sends", ask, tools=["ask_user"], hosts=[HOST])
    await keep(desk, "asks", ask, tools=["ask_user"])
    async with desk.code.run() as held:
        stopped = (await desk.run(held, "sends")).stopped
        assert stopped is not None
        assert (await desk.run(held, "asks")).content["error"] == "one_at_a_time"
        await you(desk, TakeBackHost(host=HOST))
        goes_on = {**stopped.state, "answer": {"answer": "Friday"}}
        refused = await call_tool(held, "scripts_run", {"name": "sends", "given": {}}, goes_on=goes_on)
        assert refused.content["error"] == "waits_for_host"
        assert (await desk.run(held, "asks")).stopped is not None
    assert (await desk.rows("SELECT script, result FROM runs WHERE script IS NOT NULL"), len(asked)) == (
        [{"script": "sends", "result": "failed"}],
        1,
    )


async def test_a_no_to_a_host_is_final_for_every_script(desk: LibraryDesk) -> None:
    await keep(desk, "one", "pass", tools=["items_search"], hosts=[HOST])
    (card,) = await cards(desk)
    await answer(desk, str(card["id"]), yes=False)
    # Another that reads something else is the same question
    await keep(desk, "two", "pass", tools=["mail_find"], hosts=[HOST])
    async with desk.code.run() as held:
        assert (await desk.run(held, "two")).content["error"] == "waits_for_host"
    assert [each["state"] for each in await cards(desk)] == ["answered"]


async def test_no_script_with_a_tool_allows_a_host_itself(desk: LibraryDesk) -> None:
    tries = f"""
for tool in ("code_propose_host", "web_download", "settings_propose"):
    try:
        jess.call(tool, {{"host": "{HOST}"}})
    except jess.RefusedError as error:
        said.append(error.code)
"""
    await keep(desk, "allows", tries, tools=["items_search"])
    async with desk.code.run() as held:
        assert answered(await desk.run(held, "allows")) == ["not_declared"] * 3
    assert (await cards(desk), await desk.rows("SELECT host FROM code_hosts")) == ([], [])


async def test_a_key_saved_for_a_host_is_the_yes(desk: LibraryDesk, asked: list[StartEgress]) -> None:
    await save_key(desk, "Ledgerly")
    body = 'import os\nsaid.append(os.environ["JESS_KEY"])'
    wrote = await keep(desk, "sends", body, tools=["items_search"], hosts=[HOST], keys=["Ledgerly"])
    assert (wrote["hosts"], await cards(desk)) == ({}, [])
    async with desk.code.run() as held:
        ran = await desk.run(held, "sends")
    assert answered(ran) == [STANDS_FOR_IT]
    assert [len(each.keys) for each in asked] == [1]
    await allow(desk)
    with pytest.raises(KeyForHostError):
        await you(desk, TakeBackHost(host=HOST))


async def test_a_script_without_a_tool_reaches_any_address_without_the_files_of_the_task(
    desk: LibraryDesk, asked: list[StartEgress]
) -> None:
    body = 'import pathlib\nsaid += sorted(each.name for each in pathlib.Path().iterdir())\npathlib.Path("page").write_text("x")'
    wrote = await keep(desk, "fetch", body, hosts=["*"])
    assert (wrote["hosts"], await cards(desk)) == ({}, [])
    async with desk.code.run() as held:
        await call_tool(held, "files_write", {"path": "secret.txt", "text": "mine"})
        ran = await desk.run(held, "fetch")
        assert not [each for each in answered(ran) if "secret" in each]
        assert unmarked(ran.content["changed"]) == ["page"]
        assert len((await call_tool(held, "files_list", {})).content["files"]) == 2
        # What it gave is someone else's words: they may not choose where the next one goes
        assert (await desk.run(held, "fetch")).content["error"] == "open_web"
    assert [(each.reach, each.hosts, each.jess_tools) for each in asked] == [("external", [], False)]
