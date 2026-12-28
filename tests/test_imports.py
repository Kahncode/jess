"""Importing (tech §4.8): a dump taken in, each thing in it known, and what became of it kept once it is gone."""

import os
import sys
import time
import uuid
from collections.abc import AsyncIterator
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import text

from jess.commands import Actor, execute, undo
from jess.commands.imports.deciding import Became, Decided, DecidePieces
from jess.commands.imports.views import Decision
from jess.commands.items.create import example_item
from jess.commands.layer import ChangeSetRow, recording
from jess.db.database import Database
from jess.settings import JessSettings
from jess.worker.imports import imports_pass
from tests.conftest import write_headers
from tests.import_desk import Importing, import_desk, tarred, zipped

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="files are read on Linux only")

TASKS = b"id,title,due\n1,Paint the door,2027-01-04\n2,Call the bank,\n"
LIST = b'[{"title": "Milk"}, {"title": "Bread"}]'
DUMP = {"README.md": b"What I had", "notes/ideas.md": b"A boat", "tasks.csv": TASKS, "shopping.json": LIST}


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[Importing]:
    async with import_desk(settings, database, user_id, tmp_path, monkeypatch) as importing:
        yield importing


async def decide(desk: Importing, *decided: Decided) -> UUID:
    async with desk.desk.desk.database.transaction(user_id=desk.desk.desk.user) as session:
        done = await execute(session, DecidePieces(decided=list(decided)), actor=Actor.YOU)
    assert done.change_set_id is not None
    return done.change_set_id


async def look_after(desk: Importing) -> None:
    """The worker's loop, then its jobs."""
    now = (await desk.desk.run("SELECT now()")).scalar_one()
    await imports_pass(desk.desk.desk.database, now)
    await desk.desk.work()


async def test_a_cut_upload_goes_on_where_it_stopped(desk: Importing) -> None:
    content = zipped(DUMP)
    import_id = (await desk.start({"dump.zip": len(content), "more.md": 4})).json()["value"]["id"]
    assert (await desk.send(import_id, content[:100])).json()["value"] == {"received": 100, "state": "uploading"}
    # Its answer was lost, so the device sends it again under another key
    again = await desk.send(import_id, content[:100])
    assert (again.status_code, again.json()["error"], again.json()["received"]) == (409, "wrong_offset", 100)
    [first, second] = await desk.get(import_id, "/files")
    assert (first["received"], second["received"]) == (100, 0)
    assert (await desk.send(import_id, content[100:] + b"more", offset=100)).status_code == 409
    assert (await desk.send(import_id, content[100:], offset=100)).json()["value"]["state"] == "uploading"
    assert (await desk.send(import_id, b"more", number=2)).json()["value"]["state"] == "reading"
    await desk.desk.work()
    assert set(await desk.pieces(import_id)) == {
        *("README.md", "notes/ideas.md", "tasks.csv:1", "tasks.csv:2", "shopping.json:1", "shopping.json:2", "more.md")
    }
    # Only what was unpacked is left
    assert [path.name for path in (desk.folder / import_id).iterdir()] == ["files"]


async def test_the_same_dump_again_is_the_same_and_what_changed_moved_or_came_is_told(desk: Importing) -> None:
    await desk.add({"dump.zip": zipped(DUMP)})
    again = await desk.compared(await desk.add({"dump.tar.gz": tarred(*DUMP.items())}, "old NOTES"))
    assert set(again.values()) == {"same"}
    assert len(again) == 6

    changed = {
        "README.md": DUMP["README.md"],
        "archive/ideas.md": DUMP["notes/ideas.md"],
        # The row of an id is the same one, wherever it is; the others are told by what they say
        "tasks.csv": b"id,title,due\n2,Call the bank,2027-02-01\n1,Paint the door,2027-01-04\n",
        "shopping.json": b'[{"title": "Eggs"}, {"title": "Milk"}, {"title": "Bread"}]',
        "new.md": b"A plane",
    }
    third = await desk.pieces(await desk.add({"dump.zip": zipped(changed)}))
    assert {at: each["compared"] for at, each in third.items()} == {
        "README.md": "same",
        "archive/ideas.md": "same",
        "tasks.csv:1": "changed",
        "tasks.csv:2": "same",
        "shopping.json:1": "new",
        "shopping.json:2": "same",
        "shopping.json:3": "same",
        "new.md": "new",
    }
    assert {at for at, each in third.items() if each["moved_from"]} == {"archive/ideas.md"}
    assert third["archive/ideas.md"]["moved_from"] == "notes/ideas.md"
    # Another source is another matter
    assert set((await desk.compared(await desk.add({"dump.zip": zipped(DUMP)}, "Notion"))).values()) == {"new"}


async def test_a_table_under_another_name_is_the_one_it_shares_rows_with(desk: Importing) -> None:
    await desk.add({"tasks-monday.csv": TASKS})
    later = await desk.add({"tasks-friday.csv": TASKS.replace(b"Call the bank", b"Go to the bank")})
    assert await desk.compared(later) == {"tasks-friday.csv:1": "same", "tasks-friday.csv:2": "changed"}


async def test_a_piece_refused_stays_so_until_it_changes(desk: Importing) -> None:
    first = await desk.pieces(await desk.add({"a.md": b"A boat", "b.md": b"A plane"}))
    change_set = await decide(
        desk, *(Decided(piece_id=each["id"], decision=Decision.REFUSED) for each in first.values())
    )
    second = await desk.pieces(await desk.add({"a.md": b"A boat", "b.md": b"A plane, red"}))
    assert {at: (each["compared"], each["decision"]) for at, each in second.items()} == {
        "a.md": ("refused", "refused"),
        "b.md": ("changed", None),
    }
    # Still refused in the third, and undoing the answer to the first takes back no later one
    third = await desk.add({"a.md": b"A boat", "b.md": b"A plane, red"})
    assert await desk.compared(third) == {"a.md": "refused", "b.md": "same"}
    async with desk.desk.desk.database.transaction(user_id=desk.desk.desk.user) as session:
        await undo(session, change_set, actor=Actor.YOU)
    assert (await desk.get(third))["undecided"] == 1


async def test_an_answer_about_an_earlier_dump_holds_for_those_read_since(desk: Importing) -> None:
    first = await desk.pieces(await desk.add({"a.md": b"A boat", "b.md": b"A plane", "c.md": b"A car"}))
    second = await desk.add({"a.md": b"A boat", "b.md": b"A plane, red", "c.md": b"A car"})
    async with desk.desk.desk.database.transaction(user_id=desk.desk.desk.user) as session:
        plane = await example_item(session, "Buy a plane")
    became = Became(kind="item", id=plane.id)
    await decide(
        desk,
        Decided(piece_id=first["a.md"]["id"], decision=Decision.REFUSED),
        Decided(piece_id=first["b.md"]["id"], decision=Decision.KEPT, became=became),
        Decided(piece_id=first["c.md"]["id"], decision=Decision.KEPT),
    )
    # Another answer to the same thing takes the place of the one that was carried over
    await decide(desk, Decided(piece_id=first["c.md"]["id"], decision=Decision.REFUSED))
    third = await desk.pieces(await desk.add({"a.md": b"A boat", "b.md": b"A plane, red", "c.md": b"A car"}))
    assert {at: (each["compared"], each["decision"]) for at, each in third.items()} == {
        "a.md": ("refused", "refused"),
        # It changed since, so it is asked about, but what it became is known
        "b.md": ("same", None),
        "c.md": ("refused", "refused"),
    }
    assert third["b.md"]["became"]["ref"] == str(plane.id)
    assert (await desk.get(second))["undecided"] == 1


async def test_a_changed_piece_says_whether_what_it_became_changed_in_jess(desk: Importing) -> None:
    pieces = await desk.pieces(await desk.add({"a.md": b"Buy a boat", "b.md": b"Buy a plane"}))
    async with desk.desk.desk.database.transaction(user_id=desk.desk.desk.user) as session:
        boat, plane = [await example_item(session, title) for title in ("Buy a boat", "Buy a plane")]
    await decide(
        desk,
        *(
            Decided(piece_id=pieces[at]["id"], decision=Decision.KEPT, became=Became(kind="item", id=item.id))
            for at, item in (("a.md", boat), ("b.md", plane))
        ),
    )
    path = f"/api/items/{boat.id}"
    changed = await desk.desk.api.patch(path, json={"title": "Buy a red boat"}, headers=write_headers("rename"))
    assert changed.status_code == 200, changed.text
    later = await desk.pieces(await desk.add({"a.md": b"Buy a big boat", "b.md": b"Buy a big plane"}))
    assert {at: (each["compared"], each["decision"], each["became"]) for at, each in later.items()} == {
        "a.md": ("changed", None, {"kind": "item", "ref": str(boat.id), "changed_since": True}),
        "b.md": ("changed", None, {"kind": "item", "ref": str(plane.id), "changed_since": False}),
    }


async def test_the_dump_goes_30_days_after_the_last_answer_and_its_rows_stay(desk: Importing) -> None:
    import_id = await desk.add({"a.md": b"A boat", "b.md": b"A plane"})
    pieces = await desk.pieces(import_id)
    old = "UPDATE imports SET read_at = now() - interval '90 days', created_at = now() - interval '90 days'"
    await desk.desk.run(old)
    [first, second] = [Decided(piece_id=each["id"], decision=Decision.KEPT) for each in pieces.values()]
    await decide(desk, first)
    await look_after(desk)
    assert (await desk.get(import_id))["dump"] == "there"  # one is still to answer
    await decide(desk, second)
    await look_after(desk)
    assert (await desk.get(import_id, f"/pieces/{first.piece_id}"))["text"] == "A boat"

    passing = ChangeSetRow(actor=Actor.SYSTEM, summary="As the days pass")
    transaction = desk.desk.desk.database.transaction(user_id=desk.desk.desk.user)
    async with transaction as session, recording(session, passing):
        await session.execute(text("UPDATE import_pieces SET decided_at = now() - interval '31 days'"))
    await look_after(desk)
    assert not (desk.folder / import_id).exists()
    left = await desk.get(import_id)
    assert (left["dump"], left["state"], left["undecided"]) == ("deleted", "ready", 0)
    assert set(await desk.pieces(import_id)) == {"a.md", "b.md"}
    gone = await desk.desk.api.get(f"/api/imports/{import_id}/pieces/{first.piece_id}")
    assert (gone.status_code, gone.json()["error"]) == (404, "dump_deleted")
    # What it held is still known
    assert set((await desk.compared(await desk.add({"a.md": b"A boat", "b.md": b"A plane"}))).values()) == {"same"}


async def test_it_is_deleted_at_once_when_asked_and_a_job_cut_short_is_finished(desk: Importing) -> None:
    import_id = await desk.add({"a.md": b"A boat"})
    path = f"/api/imports/{import_id}/dump"
    assert (await desk.desk.api.delete(path, headers=write_headers("delete"))).status_code == 200
    # The worker was stopped before it ran
    await desk.desk.run("DELETE FROM procrastinate_jobs")
    assert (desk.folder / import_id).exists()
    await look_after(desk)
    assert not (desk.folder / import_id).exists()
    assert (await desk.get(import_id))["dump"] == "deleted"


async def test_a_reading_cut_short_starts_again_and_one_that_never_ends_is_given_up(desk: Importing) -> None:
    import_id = (await desk.start({"a.zip": len(content := zipped(DUMP))})).json()["value"]["id"]
    await desk.send(import_id, content)
    # Taken by a worker that was stopped as it unpacked
    await desk.desk.run("DELETE FROM procrastinate_jobs")
    taken = "UPDATE imports SET lease = uuidv7(), tries = :tries, lease_until = now() + :left * interval '1 minute'"
    await desk.desk.run(taken, tries=1, left=5)
    (desk.folder / import_id / "files").mkdir()
    (desk.folder / import_id / "files" / "1").write_bytes(b"half")
    await look_after(desk)
    assert (await desk.get(import_id))["state"] == "reading"
    await desk.desk.run(taken, tries=1, left=-1)
    await look_after(desk)
    assert len(await desk.pieces(import_id)) == 6

    await desk.desk.run("UPDATE imports SET state = 'reading', read_at = NULL")
    await desk.desk.run(taken, tries=3, left=-1)
    await look_after(desk)
    given_up = await desk.get(import_id)
    assert (given_up["state"], given_up["failure"]) == ("failed", "stopped")


async def test_a_refused_dump_says_why_and_is_deleted(desk: Importing) -> None:
    import_id = await desk.add({"dump.zip": zipped({"../out.md": "x"})})
    refused = await desk.get(import_id)
    assert (refused["state"], refused["failure"]) == ("failed", "leads_outside")
    await look_after(desk)
    assert not (desk.folder / import_id).exists()
    assert (await desk.start({"../out.md": 1})).status_code == 422
    too_large = await desk.start({"a": 2**30, "b": 1})
    assert (too_large.status_code, too_large.json()["error"]) == (413, "too_large")


async def test_a_dump_that_going_back_or_a_restore_left_out_is_asked_for_again(desk: Importing) -> None:
    ready, piece = await desk.add({"a.md": b"A boat"}), "a.md"
    piece_id = (await desk.pieces(ready))[piece]["id"]
    content = zipped(DUMP)
    cut, reading = [(await desk.start({"a.zip": len(content)})).json()["value"]["id"] for _ in range(2)]
    await desk.send(cut, content[:100])
    await desk.send(reading, content)
    for each in desk.folder.iterdir():
        each.rename(desk.folder.parent / f"gone-{each.name}")
    await desk.desk.work()

    for import_id, state in ((ready, "ready"), (reading, "failed")):
        said = await desk.get(import_id)
        assert (said["state"], said["dump"], said["failure"]) == (state, "missing", "file_missing")
    lost = await desk.desk.api.get(f"/api/imports/{ready}/pieces/{piece_id}")
    assert (lost.status_code, lost.json()["error"]) == (404, "file_missing")
    # A cut upload just goes on, from the start
    assert [each["received"] for each in await desk.get(cut, "/files")] == [0]


async def test_a_folder_with_no_import_goes_once_no_going_back_can_be_undone(desk: Importing) -> None:
    recent, old = desk.folder / str(uuid.uuid7()), desk.folder / str(uuid.uuid7())
    for each, days in ((recent, 1), (old, 31)):
        each.mkdir(parents=True)
        then = time.time() - days * 24 * 3600
        os.utime(each, (then, then))
    await look_after(desk)
    assert (recent.exists(), old.exists()) == (True, False)
