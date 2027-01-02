"""A configuration pasted in a chat (tech §5.2): its keys go to the vault, and reach no model, no log and no row."""

import json
import logging
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import pytest

from jess.commands.layer import CommandError
from jess.commands.mcp.finding.pasted import take_configurations
from jess.db.database import Database
from jess.settings import JessSettings
from tests.fake_mcp import ADDRESS, KEY
from tests.fake_openrouter import says
from tests.finding_desk import FindingDesk, finding_desk
from tests.mcp_desk import everything_kept
from tests.test_chat_pictures import WHAT_I_SEE

# Neither looks like a key: only its place says that it is one
PACKAGE_KEY = "correct horse battery"
PASTED = {
    "mcpServers": {
        "Ledgerly": {"type": "http", "url": ADDRESS, "headers": {"Authorization": f"Bearer {KEY}"}},
        "Notes": {"command": "uvx", "args": ["notes-mcp"], "env": {"NOTES_TOKEN": PACKAGE_KEY}},
        "Boxes": {"command": "docker", "args": ["run", "-e", f"BOX_TOKEN={KEY}", "boxes"]},
    }
}


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[FindingDesk]:
    async with finding_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        yield desk


async def test_a_pasted_key_reaches_the_vault_alone(
    desk: FindingDesk, caplog: pytest.LogCaptureFixture, capsys: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    chat = desk.web.chat
    chat.outside.answers = [says("They are on their cards.")]
    said = await chat.talk(f"Connect these, please:\n```json\n{json.dumps(PASTED, indent=2)}\n```\nThanks")

    assert said["messages"][0]["text"].startswith("Connect these, please:")
    assert "Boxes: can't be connected, it needs Docker" in said["messages"][0]["text"]
    assert [each["found"]["name"] for each in said["connections"]] == ["Ledgerly", "Notes"]
    assert said["connections"][1]["found"]["package"]["keys"] == ["NOTES_TOKEN"]
    # Nothing was sent to it before your yes, with its key or without
    assert not [each for each in desk.server.requests if "authorization" in each.headers]

    printed = capsys.readouterr()
    told = "".join(each.content.decode() for each in chat.outside.calls)
    assert "kept apart" in told
    everywhere = told + await everything_kept(chat.work) + json.dumps(said) + caplog.text + printed.out + printed.err
    for key in (KEY, PACKAGE_KEY):
        assert key not in everywhere

    # It is in the vault: your yes is all that was missing
    server = await desk.yes(said["connections"][0])
    assert (await chat.write("POST", f"/mcp/servers/{server['id']}/try"))["value"]["health"] == "working"


async def test_removing_a_pasted_one_before_your_yes_closes_its_card(desk: FindingDesk) -> None:
    chat = desk.web.chat
    chat.outside.answers = [says("They are on their cards.")]
    removed, kept = (await chat.talk(json.dumps(PASTED)))["connections"]
    await chat.write("DELETE", f"/mcp/servers/{removed['server_id']}")
    states = [(await chat.read(f"/decisions/{each['card']['id']}"))["state"] for each in (removed, kept)]
    assert states == ["dismissed", "open"]


async def test_servers_that_share_a_package_or_an_address_have_a_card_each(desk: FindingDesk) -> None:
    runs = {
        name: {"command": "npx", "args": ["-y", "remote-mcp", f"https://{name}.example.com/mcp"]}
        for name in ("work", "home")
    }
    accounts = {
        name: {"type": "http", "url": ADDRESS, "headers": {"Authorization": f"Bearer {KEY}-{name}"}}
        for name in ("mine", "ours")
    }
    desk.web.chat.outside.answers = [says("They are on their cards.")]
    said = await desk.web.chat.talk(json.dumps({"mcpServers": runs | accounts}))

    assert [each["found"]["name"] for each in said["connections"]] == ["work", "home", "mine", "ours"]
    assert {each["card"]["state"] for each in said["connections"]} == {"open"}
    assert len({each["card"]["id"] for each in said["connections"]}) == 4


async def test_one_that_can_not_be_read_is_refused_and_nothing_is_kept(desk: FindingDesk) -> None:
    cut = json.dumps(PASTED)[:-30]
    answer = await desk.web.chat.write("POST", "/chats", {"text": f"Connect {cut}"}, 422)
    assert answer["error"] == "not_a_configuration"
    assert KEY not in json.dumps(answer) + await everything_kept(desk.web.chat.work)
    assert desk.web.chat.outside.calls == []


async def test_a_message_refused_for_its_picture_leaves_no_key_in_the_vault(desk: FindingDesk, user_id: UUID) -> None:
    chat = desk.web.chat
    before = await chat.models.secrets.held(user_id)
    body = {
        "text": json.dumps(PASTED),
        "pictures": [WHAT_I_SEE],
        "model": {"place": "openrouter", "model": "cedar/small"},
    }
    assert (await chat.write("POST", "/chats", body, 409))["error"] == "no_vision"
    assert await chat.models.secrets.held(user_id) == before


@pytest.mark.parametrize(
    "text",
    [
        '{"link": "see below"}',
        "What is mcpServers?",
        "a {b} c",
        'Why does this fail? {"id": 7, "url": "https://api.shop.example/orders/7", "total": 12}',
        '[{"title": "One", "url": "https://news.example/1"}, {"title": "Two", "url": "https://news.example/2"}]',
        '{"name": "shop", "repository": {"type": "git", "url": "https://git.example/shop"}}',
        '{"method": "POST", "url": "https://api.shop.example/orders", "headers": {"Accept": "text/html"}}',
        '{"tasks": [{"label": "build", "command": "tsc", "args": ["-p", "."]}]}',
        "fetch(u, {method:'POST', headers: {'Accept': 'text/html'}})",
        '{"root": true, "env": {"browser": true}, "rules": {}}',
        "module.exports = {'env': {'browser': true}, rules: {}}",
    ],
)
def test_other_text_is_left_as_it_is(text: str) -> None:
    pasted = take_configurations(text)
    assert (pasted.text, pasted.servers) == (text, [])


@pytest.mark.parametrize(
    "server",
    [
        {"type": "http", "url": ADDRESS},
        {"url": ADDRESS, "headers": {"X-Notes": PACKAGE_KEY}},
        {"command": "cmd", "args": ["/c", "npx", "-y", "notes-mcp"]},
        {"command": "/home/me/notes", "env": {"NOTES_TOKEN": PACKAGE_KEY}},
        {"command": "notes", "args": ["--api-key", PACKAGE_KEY]},
    ],
)
def test_a_server_without_the_name_of_its_list_is_taken_too(server: dict[str, object]) -> None:
    for said in (server, {"Notes": server}, {"kept": [{"Notes": server}]}):
        pasted = take_configurations(f"This: {json.dumps(said)}")
        assert len(pasted.servers) == 1
        assert PACKAGE_KEY not in pasted.text
    if PACKAGE_KEY in (whole := json.dumps({"Notes": server})):
        with pytest.raises(CommandError):
            take_configurations(whole[: whole.index(PACKAGE_KEY) + 9])


def test_a_configuration_beside_one_that_is_cut_is_refused() -> None:
    whole = json.dumps(PASTED)
    with pytest.raises(CommandError):
        take_configurations(f"{whole}\n{whole[:-9]}")
