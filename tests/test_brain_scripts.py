"""A script's page in the Brain (features §17): what it shows, your own change to it, and what you decide of it."""

from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
from httpx2 import AsyncClient

from jess.commands import Actor, undo
from jess.commands.library import listing
from jess.commands.library.listing import script_index
from jess.commands.library.used_by import used_by_routines
from jess.commands.secrets.client import SecretsClient
from jess.db.database import Database
from jess.jobs import Work
from jess.settings import DataSettings, JessSettings, SecretsSettings
from tests.brain_desk import data_folder
from tests.code_desk import code_desk
from tests.conftest import ScratchDatabase, write_headers
from tests.items import space
from tests.library_desk import FAILS, FILES, SCRIPT, TESTS, TOTAL, LibraryDesk, library_desk
from tests.script_desk import HOST, allow, keep

PAGE = "/api/library/scripts/total"


@pytest.fixture
def settings(migrated_database: ScratchDatabase, tmp_path: Path) -> JessSettings:
    return migrated_database.settings().model_copy(
        update={"data": DataSettings(root=data_folder(tmp_path / "dätä of"))}
    )


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[LibraryDesk]:
    """With a stand-in for the checks."""
    root, work, client = settings.data.root, Work(database, user_id), SecretsClient(SecretsSettings())
    assert root is not None
    async with (
        code_desk(settings, work, client, tmp_path, monkeypatch) as code,
        library_desk(code, root, monkeypatch) as desk,
    ):
        yield desk


async def _write(desk: LibraryDesk) -> None:
    async with desk.code.run() as held:
        wrote = await desk.write(held, FILES)
    assert wrote.status == "done", wrote.content


async def _put(api: AsyncClient, what: str, body: dict[str, Any], method: str = "PUT") -> dict[str, Any]:
    done = await api.request(method, f"{PAGE}{what}", json=body, headers=write_headers())
    assert done.status_code == 200, done.text
    return done.json()


async def _page(api: AsyncClient) -> dict[str, Any]:
    return (await api.get(PAGE)).json()


async def test_your_change_that_fails_is_kept_out_of_use_and_one_that_passes_is_used(
    api: AsyncClient, desk: LibraryDesk
) -> None:
    await _write(desk)
    page = await _page(api)
    assert (page["code"], page["tests_count"], page["edit"], page["ran"]) == (SCRIPT, 1, None, 0)
    assert page["checked_at"]

    saved = await _put(api, "", {"code": SCRIPT + FAILS, "tests": TESTS, "version": page["version"]})
    kept = saved["value"]
    assert (kept["code"], kept["edit"]["code"], kept["edit"]["problem"]) == (SCRIPT, SCRIPT + FAILS, TOTAL)
    assert "isn't in use" in saved["summary"]
    # What was checked isn't checked again, and the last good version runs
    checks = len(desk.checked)
    async with desk.code.run() as held:
        assert (await desk.run(held, amounts=["2"])).status == "done"
    assert len(desk.checked) == checks

    # On what is there now, not on what was
    stale = {"code": SCRIPT, "tests": TESTS, "version": page["version"]}
    refused = await api.put(PAGE, json=stale, headers=write_headers())
    assert (refused.status_code, refused.json()["error"]) == (409, "changed_meanwhile")

    better = SCRIPT.replace("Adds up", "Sums")
    used = await _put(api, "", {"code": better, "tests": TESTS, "version": kept["version"]})
    assert (used["value"]["code"], used["value"]["edit"]) == (better, None)
    assert used["value"]["description"].startswith("Sums")

    async with desk.code.work.transaction() as session:
        await undo(session, UUID(used["change_set_id"]), actor=Actor.YOU)
        await undo(session, UUID(saved["change_set_id"]), actor=Actor.YOU)
    undone = await _page(api)
    assert (undone["code"], undone["edit"]) == (SCRIPT, None)
    assert desk.path(TOTAL).read_text() == SCRIPT


async def test_going_back_checks_the_version_and_changes_nothing_when_it_fails(
    api: AsyncClient, desk: LibraryDesk
) -> None:
    await _write(desk)
    first = await _page(api)
    better = SCRIPT.replace("Adds up", "Sums")
    after = await _put(api, "", {"code": better, "tests": TESTS, "version": first["version"]})
    to = {"id": first["versions"][0]["id"], "version": after["value"]["version"]}
    back = await _put(api, "/go-back", to, "POST")
    assert back["value"]["code"] == SCRIPT

    broken = await _put(api, "", {"code": SCRIPT + FAILS, "tests": TESTS, "version": back["value"]["version"]})
    failing = broken["value"]["versions"][0]["id"]
    mended = await _put(api, "", {"code": SCRIPT, "tests": TESTS, "version": broken["value"]["version"]})
    to = {"id": failing, "version": mended["value"]["version"]}
    refused = await api.post(f"{PAGE}/go-back", json=to, headers=write_headers())
    assert (refused.status_code, refused.json()["error"]) == (422, "checks_failed")
    assert (await _page(api))["code"] == SCRIPT


async def test_a_locked_script_is_changed_by_you_alone(api: AsyncClient, desk: LibraryDesk) -> None:
    await _write(desk)
    await _put(api, "/locked", {"locked": True})
    async with desk.code.run() as held:
        for each in FILES:
            changed = await desk.write(held, [{**each, "text": f"{each['text']}\n# More\n"}])
            assert (changed.status, changed.content["error"]) == ("refused", "locked"), changed.content
    page = await _page(api)
    assert (page["code"], page["locked"]) == (SCRIPT, True)
    yours = await _put(api, "", {"code": f"{SCRIPT}# Mine\n", "tests": TESTS, "version": page["version"]})
    assert yours["value"]["code"].endswith("# Mine\n")


async def test_what_you_pin_and_limit_is_what_a_conversation_starts_with(
    api: AsyncClient, desk: LibraryDesk, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _write(desk)
    await keep(desk, "a_first", "said.append('x')")
    # Room for one of the two
    monkeypatch.setattr(listing, "INDEX_MAX", len(listing._HEAD) + 100)  # noqa: SLF001
    async with desk.code.work.transaction() as session:
        home = await space(session, "Home")
        assert "- total:" not in (await script_index(session, []) or "")
    await _put(api, "/pinned", {"pinned": True})
    async with desk.code.work.transaction() as session:
        assert "- total:" in (await script_index(session, []) or "")
    limited = await _put(api, "/space", {"space_id": str(home)})
    assert limited["value"]["space_id"] == str(home)
    async with desk.code.work.transaction() as session:
        assert "- total:" not in (await script_index(session, []) or "")
    assert (await _put(api, "/space", {"space_id": None}))["value"]["space_id"] is None


async def test_a_service_names_the_scripts_that_stop_without_it(api: AsyncClient, desk: LibraryDesk) -> None:
    await keep(desk, "ledger", "said.append('ran')", tools=("mail_find",), hosts=(HOST,))
    assert (await api.get("/api/library/scripts/ledger")).json()["waits_for"] == [HOST]
    await allow(desk)
    (service,) = (await api.get("/api/library/services")).json()
    assert (service["host"], service["stops"], service["key"]) == (HOST, ["ledger"], None)
    taken = await api.post("/api/library/services/take-back", json={"host": HOST}, headers=write_headers())
    assert taken.json()["value"] == ["ledger"]
    assert (await api.get("/api/library/services")).json() == []


async def test_a_routine_uses_the_scripts_its_runs_ran(api: AsyncClient, desk: LibraryDesk) -> None:
    await _write(desk)
    async with desk.code.run() as held:
        await desk.run(held, amounts=["2"])
        async with desk.code.work.transaction() as session:
            assert await used_by_routines(session) == {}
        await desk.rows(
            "UPDATE runs SET routine = 'mail.sort', trigger = 'test_fire' WHERE id = :id RETURNING id", id=held.id
        )
        page = await _page(api)
        assert [each["routine"] for each in page["routines"]] == ["mail.sort"]
        (sorts,) = [each for each in (await api.get("/api/automations")).json() if each["routine"] == "mail.sort"]
        assert sorts["uses"] == [{"kind": "script", "name": "total"}]
