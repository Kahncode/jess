"""
What you let Jess see in Drive (D184): the sign-in asks for no more than it needs, and the vault holds to it at once.

Jess's API and the real `secrets` service, with a fake Google beyond it.
"""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import pytest
from httpx2 import Response

from jess.commands import Actor, undo
from jess.commands.connections.broker import files_through
from jess.commands.drive.opening import open_files
from jess.commands.secrets.refusals import SecretsUnavailableError
from jess.db.database import Database
from jess.providers.files import FilesProvider
from jess.providers.google.drive import GoogleDrive
from jess.settings import JessSettings
from shared.sign_in_contract import Provider, connection_name
from tests.conftest import write_headers
from tests.connected_jess import ConnectedJess, connected_jess
from tests.fake_google.drive_api import FOLDER, FakeDrive

ACCOUNT = "1001"
FOLDERS = {"sees": "folders", "folders": ["ski", "gone"]}


@dataclass
class Desk:
    jess: ConnectedJess
    database: Database
    user: UUID
    account: UUID

    @property
    def drive(self) -> FakeDrive:
        return self.jess.google.accounts[ACCOUNT].drive

    async def put(self, **choice: Any) -> Response:  # noqa: ANN401
        path = f"/api/connections/{self.account}/drive"
        return await self.jess.api.put(path, headers=write_headers(), json=choice)

    async def choose(self, **choice: Any) -> dict[str, Any]:  # noqa: ANN401
        chosen = await self.put(**choice)
        assert chosen.status_code == 200, chosen.text
        return chosen.json()["value"]

    async def shown(self) -> dict[str, Any]:
        shown = await self.jess.api.get(f"/api/connections/{self.account}/drive")
        assert shown.status_code == 200, shown.text
        return shown.json()

    async def view(self) -> dict[str, Any]:
        (connection,) = await self.jess.list()
        return connection

    async def asks(self) -> set[str]:
        """What the next sign-in asks Google for, but the account's id."""
        (scope,) = parse_qs(urlsplit(await self.jess.address(str(self.account))).query)["scope"]
        return {each.rpartition("/")[2] for each in scope.split()} - {"openid"}

    async def sign_in(self, **given: str) -> None:
        assert await self.jess.sign_in(str(self.account), ACCOUNT, **given) == {"connected": str(self.account)}

    async def files_as_told(self) -> FilesProvider:
        """The account's Drive without telling `secrets` anything, as a `jess` that forgets to would have it."""
        name = connection_name(Provider.GOOGLE, self.account)
        return files_through(self.jess.secrets, await self.jess.secrets.signed_in_account(self.user, name))


@pytest.fixture
async def desk(settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path) -> AsyncIterator[Desk]:
    async with connected_jess(settings, database, user_id, tmp_path) as jess:
        desk = Desk(jess, database, user_id, UUID(await jess.add()))
        await desk.sign_in()
        desk.drive.put("ski", "Ski week", kind=FOLDER)
        desk.drive.put("cabin", "Cabin", parents=("ski",))
        yield desk


async def test_each_choice_asks_for_its_permission_alone(desk: Desk) -> None:
    first = await desk.view()
    assert (first["drive"], first["missing"]) == ({"sees": "made", "write": False, "folders": []}, [])
    assert "drive_files" in first["granted"]

    assert (await desk.choose(sees="meet"))["missing"] == ["drive_meet"]
    assert await desk.asks() == {"drive.meet.readonly"}
    assert (await desk.choose(**FOLDERS))["missing"] == ["drive_read"]
    assert await desk.asks() == {"drive.readonly"}
    await desk.choose(**FOLDERS, write=True)
    assert await desk.asks() == {"drive"}
    await desk.sign_in()

    # What was allowed has the rest in it: nothing is asked again for less
    assert (await desk.choose(**FOLDERS))["missing"] == []
    assert (await desk.choose(sees="meet"))["missing"] == []


async def test_choosing_less_holds_before_the_answer_and_after_an_undo(desk: Desk) -> None:
    await desk.choose(sees="all")
    await desk.sign_in()
    files = await desk.files_as_told()
    assert await files.find("cabin") is not None

    less = (await desk.put(sees="made")).json()
    assert await files.find("cabin") is None

    # Its undo is told with the next use
    async with desk.database.transaction(user_id=desk.user) as session:
        await undo(session, UUID(less["change_set_id"]), actor=Actor.YOU)
    async with desk.database.transaction(user_id=desk.user) as session:
        assert await (await open_files(session, desk.jess.secrets, desk.account)).find("cabin") is not None


async def test_choosing_less_does_not_wait_for_the_folders_to_be_counted(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    await desk.choose(**FOLDERS)
    await desk.sign_in()
    counting, let_go = asyncio.Event(), asyncio.Event()

    async def held(*_: object) -> None:
        counting.set()
        await let_go.wait()

    monkeypatch.setattr(GoogleDrive, "count", held)
    files = await desk.files_as_told()
    async with asyncio.timeout(20), asyncio.TaskGroup() as tasks:
        shown = tasks.create_task(desk.shown())
        await counting.wait()
        assert await files.find("cabin") is not None
        await desk.choose(sees="made")
        assert await files.find("cabin") is None
        assert not shown.done()
        let_go.set()


async def test_a_vault_that_does_not_answer_leaves_the_choice_as_it_was(
    desk: Desk, monkeypatch: pytest.MonkeyPatch
) -> None:
    await desk.choose(sees="all")

    async def down(*_: object) -> None:
        raise SecretsUnavailableError

    monkeypatch.setattr(desk.jess.secrets, "keep_drive", down)
    assert (await desk.put(sees="made")).status_code == 503
    assert (await desk.view())["drive"]["sees"] == "all"


def _folder(folder_id: str, name: str | None = None, files: int | None = None) -> dict[str, Any]:
    return {"id": folder_id, "name": name, "files": files, "more": False}


async def test_the_test_says_what_drive_lacks_and_names_the_folders(desk: Desk) -> None:
    async def tested() -> dict[str, Any]:
        tried = await desk.jess.test(str(desk.account))
        # Drive alone never stops the calendars
        assert (tried["problem"], tried["connection"]["health"]) == (None, "working")
        return await desk.shown()

    assert await tested() == {"problem": None, "folders": []}
    await desk.choose(**FOLDERS)
    unnamed = [_folder("ski"), _folder("gone")]
    found = await tested()
    assert (found["problem"]["permission"], found["folders"]) == ("drive_read", unnamed)
    await desk.sign_in(without="drive.readonly")
    assert (await tested())["problem"]["permission"] == "drive_read"

    await desk.sign_in()
    named = [_folder("ski", "Ski week", 1), _folder("gone")]
    assert await tested() == {"problem": None, "folders": named}

    desk.jess.google.switched_off.add("drive")
    problem = (await tested())["problem"]
    assert (problem["problem"], problem["api"]) == ("api_switched_off", "files")


@pytest.mark.parametrize(
    "choice", [{"sees": "meet", "write": True}, {"sees": "folders", "folders": ["../salary"]}, {"sees": "everything"}]
)
async def test_a_choice_that_cannot_be_is_refused(desk: Desk, choice: dict[str, Any]) -> None:
    assert (await desk.put(**choice)).status_code == 422
