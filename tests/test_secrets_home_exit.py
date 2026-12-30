"""`secrets` and the home route's container (tech §5.5): a key that is kept nowhere, and what Tailscale says, read with care."""

import json
import os
import time
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from httpx2 import ASGITransport, AsyncClient
from structlog.testing import capture_logs

from jess_secrets.crypto import new_key
from jess_secrets.vault import Vault
from shared.home_contract import HomeExit, JoinProblem
from tests.fake_tailscale import HOME, SERVER, TAGGED, HomeExitContainer, home_exit
from tests.secrets_service import TOKEN, service

USER = UUID("01900000-0000-7000-8000-000000000001")


class Desk:
    """The service, and the folder it shares with `home-exit`."""

    def __init__(self, folder: Path, client: AsyncClient) -> None:
        self.shared, self.vault = folder / "desk", folder / "vault"
        self.client = client

    async def view(self) -> HomeExit:
        return HomeExit.model_validate_json((await self.client.get("/home-exit")).content)

    async def give(self, key: str) -> int:
        opened = await self.client.post("/home-exit/fields", json={"user": str(USER)})
        return (await self.client.post(f"/fields/{opened.json()['token']}", content=key.encode())).status_code

    def asked_host(self) -> object:
        return json.loads((self.vault / "home-route.json").read_text(encoding="utf-8"))

    def says(self, **changes: Any) -> None:  # noqa: ANN401
        """What `home-exit` writes: Tailscale's own answer, shortened."""
        said = {
            "BackendState": "Running",
            "Self": {"HostName": "jess-exit", "Tags": ["tag:jess-exit"], "TailscaleIPs": ["100.64.0.3"]},
            "Peer": {"nodekey:1": device("home-pc", HOME, ExitNodeOption=True, ExitNode=True)},
        }
        (self.shared / "status.json").write_text(json.dumps(said | changes), encoding="utf-8")


def device(name: str, address: str, **about: object) -> dict[str, object]:
    return {"HostName": name, "DNSName": f"{name}.tail.example.", "TailscaleIPs": [address, "fd7a::1"]} | about


@pytest.fixture
async def desk(tmp_path: Path) -> AsyncIterator[Desk]:
    for name in ("desk", "vault"):
        (tmp_path / name).mkdir()
    app = service(Vault.open(tmp_path / "vault" / "vault.db", new_key()), home_exit=tmp_path / "desk")
    headers = {"Authorization": f"Bearer {TOKEN}"}
    async with AsyncClient(transport=ASGITransport(app), base_url="http://secrets", headers=headers) as client:
        yield Desk(tmp_path, client)


async def test_the_key_is_handed_over_and_is_in_nothing_else(desk: Desk) -> None:
    with capture_logs() as logs:
        for wrong in ("tskey-client-invented", "tskey-auth-", "tskey-auth-a b", f"{TAGGED}\n--login-server=x"):
            assert await desk.give(wrong) == 422
        assert not list(desk.shared.iterdir())
        assert await desk.give(f" {TAGGED}\n") == 200
    [key] = desk.shared.iterdir()
    assert (key.name, key.read_text(encoding="utf-8"), key.stat().st_mode & 0o777) == ("key", TAGGED, 0o600)
    assert desk.asked_host() == {"format": 1, "on": True}
    assert await desk.view() == HomeExit(joining=True)
    kept = [path.read_bytes() for path in desk.vault.rglob("*") if path.is_file()]
    assert not [each for each in [*kept, str(logs).encode()] if b"tskey-auth" in each]

    assert (await desk.client.delete("/home-exit")).status_code == 204
    assert (list(desk.shared.iterdir()), desk.asked_host()) == ([], {"format": 1, "on": False})


def _host_failed(desk: Desk) -> None:
    (desk.vault / "home-route.failed").touch()


def _an_hour_passed(desk: Desk) -> None:
    before = time.time() - 60 * 60 - 1
    os.utime(desk.shared / "key", (before, before))


@pytest.mark.parametrize("fail", [_host_failed, _an_hour_passed])
async def test_a_key_that_nothing_will_take_is_deleted_and_another_can_be_given(
    desk: Desk, fail: Callable[[Desk], None]
) -> None:
    assert await desk.give(TAGGED) == 200
    fail(desk)
    for _ in range(2):
        assert await desk.view() == HomeExit(problem=JoinProblem.NOT_STARTED)
    assert not (desk.shared / "key").exists()
    assert await desk.give(TAGGED) == 200
    assert await desk.view() == HomeExit(joining=True)


async def test_while_it_runs_it_takes_the_key_whatever_the_host_couldn_t_do(desk: Desk) -> None:
    desk.says()
    assert await desk.give(TAGGED) == 200
    _host_failed(desk)
    assert (await desk.view()).joining


async def test_a_computer_is_on_only_while_it_is_allowed_answers_and_no_other_was_chosen(desk: Desk) -> None:
    answered = desk.shared / "answered"
    answered.touch()
    desk.says()
    assert (await desk.view()).on

    other = device("old-laptop", "100.64.0.7", ExitNodeOption=True)
    strange = {"HostName": 7, "ExitNodeOption": "perhaps"}
    server = device("jess", SERVER) | {"DNSName": "JESS.test."}
    home = device("home-pc", HOME, ExitNode=True)
    desk.says(Peer={"1": home | {"ExitNodeOption": True}, "2": other, "3": strange, "4": server})
    view = await desk.view()
    assert [each.name for each in view.computers] == ["home-pc", "old-laptop"]
    assert (str(view.server), str(view.chosen), view.on) == (SERVER, HOME, True)

    for address, status in ((SERVER, 422), ("100.64.0.7", 204)):
        assert (await desk.client.put("/home-exit/computer", json={"address": address})).status_code == status
    view = await desk.view()
    assert (str(view.chosen), view.on) == ("100.64.0.7", False)
    (desk.shared / "choice").unlink()

    desk.says(Peer={"1": home | {"ExitNodeOption": False}})
    assert not (await desk.view()).on
    desk.says()
    answered.unlink()
    assert not (await desk.view()).on


def _untagged(desk: Desk) -> None:
    desk.says(Self={"HostName": "jess-exit", "TailscaleIPs": ["100.64.0.3"]})


def _old(desk: Desk) -> None:
    desk.says()
    a_minute_ago = time.time() - 61
    os.utime(desk.shared / "status.json", (a_minute_ago, a_minute_ago))


def _elsewhere(desk: Desk) -> None:
    desk.says()
    (desk.shared / "status.json").rename(desk.vault / "status.json")
    (desk.shared / "status.json").symlink_to(desk.vault / "status.json")


@pytest.mark.parametrize("write", [_untagged, _old, _elsewhere])
async def test_what_it_can_t_trust_is_not_in_your_tailnet(desk: Desk, write: Callable[[Desk], None]) -> None:
    (desk.shared / "answered").touch()
    write(desk)
    view = await desk.view()
    assert (view.joined, view.computers, view.on) == (False, [], False)


async def test_with_the_shipped_container_from_the_key_to_the_way_out(tmp_path: Path) -> None:
    with home_exit(tmp_path / "home") as home:
        shared = service(Vault.open(tmp_path / "v.db", new_key()), home_exit=home.desk)
        headers = {"Authorization": f"Bearer {TOKEN}"}
        async with AsyncClient(transport=ASGITransport(shared), base_url="http://secrets", headers=headers) as client:
            await _joins(Desk(tmp_path, client), home)


async def _joins(desk: Desk, home: HomeExitContainer) -> None:
    key = home.desk / "key"
    assert await desk.give("tskey-auth-untagged-invented") == 200
    home.until(lambda: not key.exists())
    assert (await desk.view()).problem == "key_untagged"
    assert await desk.give(TAGGED) == 200
    home.until(lambda: not key.exists())
    view = await desk.view()
    assert (view.running, view.joined, view.problem, view.chosen) == (True, True, None, None)
    assert (await desk.client.put("/home-exit/computer", json={"address": HOME})).status_code == 204
    home.until((home.desk / "answered").exists)
    assert (await desk.view()).on
