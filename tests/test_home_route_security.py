"""What keeps the home route out of your networks (tech §1.18, §5.5, D191): the addresses, its test and the self-check."""

import io
from collections.abc import AsyncIterator
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from pydantic import HttpUrl
from sqlalchemy import text

from jess.db.database import Database
from jess.settings import JessSettings
from jess.web.home import testing, trying
from jess.web.home.probe import CLOSED, ELSEWHERE, probe_home_route
from jess_sandbox import asked
from tests import connected_jess as jess_there
from tests.conftest import write_headers
from tests.connected_jess import VALUE_HEADERS, ConnectedJess, connected_jess
from tests.egress_stand_in import stand_in_egress
from tests.fake_openrouter import calls, says
from tests.home_desk import (
    COMPUTER,
    HOME_ADDRESS,
    SEEN_AT,
    SERVER,
    SERVER_ADDRESS,
    Beyond,
    FakeHomeExit,
    fake_home_exit,
)
from tests.sandbox_desk import Running, running_sandbox
from tests.secrets_service import service
from tests.web_desk import Page, reports, web_desk

START = "http://trains.example/times"
INSIDE = [
    "http://192.168.1.1/",
    "http://100.64.0.2:443/",
    "http://169.254.169.254/latest",
    "https://jess.tail1.ts.net/",
]


async def test_an_address_inside_a_network_is_never_asked_of_home_nor_a_redirect_to_one(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async with web_desk(settings, database, user_id, tmp_path, monkeypatch) as desk:
        await desk.home.turned_on(desk.chat.work)
        moved = [f"http://moved{number}.example/" for number in range(len(INSIDE))]
        desk.from_home.pages = {each: Page(status=302, location=to) for each, to in zip(moved, INSIDE, strict=True)}
        steps = [calls("web_open", address=each) for each in (*INSIDE, *moved)]
        chat = await desk.ask(f"Read {' '.join((*INSIDE, *moved))}", *steps, reports("No"), then=says("No."))
        tools = chat["messages"][-1]["work"]["tools"][1:]
        assert {(each["status"], each["said"]) for each in tools} == {("refused", "address_refused")}
        assert len(tools) == len(steps)
        assert (desk.from_home.opened, desk.web.opened) == (moved, [])


@dataclass
class Desk:
    jess: ConnectedJess
    database: Database
    settings: JessSettings
    exit: FakeHomeExit
    home: Beyond
    user: UUID
    sandbox: Running

    def stop_home(self) -> None:
        """Nothing answers in the place of its proxy."""
        self.sandbox.service.proxies = {**self.sandbox.service.proxies, "home": ("127.0.0.1", 9)}

    async def test(self) -> dict[str, Any]:
        answer = await self.jess.write("/api/home-route/test", {"address": str(COMPUTER.address)})
        assert answer.status_code == 200, answer.text
        return answer.json()

    async def view(self) -> dict[str, Any]:
        return (await self.jess.api.get("/api/home-route")).json()

    async def probe(self) -> dict[str, bool]:
        return await probe_home_route(self.database, self.jess.secrets, self.settings, io.StringIO())


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Desk]:
    monkeypatch.setattr(testing, "_ANSWERS_WITHIN_SECONDS", 0)
    # Room for its threads: all the processes of this user count
    monkeypatch.setattr(asked, "MOST", replace(asked.MOST, processes=5000))
    monkeypatch.setattr(trying, "_LIMITS", replace(trying._LIMITS, processes=5000))  # noqa: SLF001
    exit_, beyond = fake_home_exit(monkeypatch), Beyond(HOME_ADDRESS)
    folders = [tmp_path / name for name in ("server", "home")]
    for each in folders:
        each.mkdir()
    with (
        stand_in_egress(folders[0], Beyond(SERVER_ADDRESS)) as direct,
        stand_in_egress(folders[1], beyond) as home,
    ):
        home.known_as = direct.known_as
        proxies = [("127.0.0.1", each.port) for each in (direct, home)]
        async with running_sandbox(tmp_path, proxies[0], home=proxies[1]) as sandbox:
            web = settings.web.model_copy(update={"seen_at": HttpUrl(SEEN_AT)})
            ours = settings.model_copy(update={"sandbox": sandbox.settings, "web": web})
            async with connected_jess(ours, database, user_id, tmp_path, egress=direct) as jess:
                home.secrets = direct.secrets
                yield Desk(jess, database, ours, exit_, beyond, user_id, sandbox)


async def test_the_test_turns_it_on_only_while_your_tailnet_doesn_t_answer(desk: Desk) -> None:
    desk.exit.says = desk.exit.says.model_copy(update={"server": SERVER})
    desk.home.wide = True
    seen = {"home_address": HOME_ADDRESS, "server_address": SERVER_ADDRESS}
    assert await desk.test() == {"problem": "tailnet_reached", **seen}
    assert (await desk.view())["turned_on"] is False
    assert await desk.probe() == {}

    desk.home.wide = False
    assert await desk.test() == {"problem": None, **seen}
    view = await desk.view()
    assert (view["turned_on"], view["on"], view["computer"]) == (True, True, COMPUTER.model_dump(mode="json"))
    assert await desk.probe() == {CLOSED: True, ELSEWHERE: True}

    # A wider rule, added since
    desk.home.wide = True
    assert await desk.probe() == {CLOSED: False, ELSEWHERE: True}
    assert (await desk.test())["problem"] == "tailnet_reached"
    assert (await desk.view())["turned_on"] is False


async def test_each_other_failure_names_itself_and_turns_the_route_off(desk: Desk) -> None:
    joined = desk.exit.says

    async def fails() -> str:
        assert (await desk.view())["turned_on"] is True
        problem = (await desk.test())["problem"]
        assert (await desk.view())["turned_on"] is False
        # As it was
        desk.exit.awake, desk.exit.says, desk.home.address = True, joined, HOME_ADDRESS
        assert (await desk.test())["problem"] is None
        return problem

    await desk.test()
    desk.home.address = SERVER_ADDRESS
    assert await fails() == "same_address"
    desk.home.address = "not an address"
    assert await fails() == "no_answer"
    desk.exit.awake = False
    assert await fails() == "computer_off"
    desk.exit.says = joined.model_copy(update={"joined": False})
    assert await fails() == "not_joined"


async def test_a_rule_that_can_t_be_tried_doesn_t_hold(desk: Desk) -> None:
    await desk.test()
    desk.exit.down = True
    assert await desk.probe() == {CLOSED: False}
    desk.exit.down, desk.exit.awake = False, False
    # Asleep, nothing goes out that way, so nothing is said to hold
    assert await desk.probe() == {}
    desk.exit.awake = True
    desk.stop_home()
    assert await desk.probe() == {CLOSED: False}


async def test_turned_off_it_leaves_your_tailnet_and_nothing_of_the_test_is_kept(desk: Desk) -> None:
    await desk.test()
    answer = await desk.jess.api.delete("/api/home-route", headers=write_headers())
    assert answer.status_code == 204
    view = await desk.view()
    assert (view["turned_on"], view["joined"], view["home_address"]) == (False, False, None)
    async with desk.database.transaction(user_id=desk.user) as session:
        said = (
            await session.execute(text("SELECT summary FROM change_sets ORDER BY created_at DESC LIMIT 2"))
        ).scalars()
        assert list(said) == ["Turned off browsing from home", "Turned on browsing from home, through study"]


async def test_the_key_goes_to_the_folder_alone_and_saving_it_shows_nothing(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, key = tmp_path / "desk", "tskey-auth-invented-8c1e44"
    folder.mkdir()
    monkeypatch.setattr(jess_there, "service", partial(service, home_exit=folder))
    async with connected_jess(settings, database, user_id, tmp_path) as jess:
        field = (await jess.write("/api/home-route/key/fields")).json()["path"]
        saved = await jess.api.post(field, headers=VALUE_HEADERS, content=key.encode())
        assert (saved.status_code, saved.json()) == (200, None)
        assert (folder / "key").read_text(encoding="utf-8").strip() == key
        assert (await jess.api.get("/api/secrets")).json() == []
        assert (await jess.api.get("/api/home-route")).json()["joining"] is True
