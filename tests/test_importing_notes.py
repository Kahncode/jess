"""Notes into the brain (features §4b, tech §4.8, D178): whole, in the user's words, and known as theirs only by their word."""

import asyncio
import sys
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from jess.chat.turns import Turns
from jess.commands.decisions.beside import FoundIn
from jess.commands.importing import notes_run
from jess.commands.injection.warning import AnswerWarning, warn
from jess.commands.layer import Actor, execute
from jess.commands.models.prices import read_prices
from jess.commands.sources import files as source_files
from jess.db.database import Database
from jess.settings import DataSettings, JessSettings, SourcesSettings
from tests.brain_desk import data_folder, files, log
from tests.conftest import ScratchDatabase
from tests.fake_openrouter import LARGE, SMALL, calls, listed, says
from tests.importing_desk import GoingThrough, going_through, note

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="files are read on Linux only")

PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(64))
I_DID, THEY_DID, SOME = 0, 1, 2


@pytest.fixture
def data(tmp_path: Path) -> Path:
    return data_folder(tmp_path)


@pytest.fixture
def settings(migrated_database: ScratchDatabase, data: Path) -> JessSettings:
    return migrated_database.settings().model_copy(update={"data": DataSettings(root=data)})


@pytest.fixture
async def desk(
    settings: JessSettings, database: Database, user_id: UUID, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[GoingThrough]:
    kept = settings.model_copy(update={"sources": SourcesSettings(root=tmp_path / "mes fichiers gardés")})
    async with going_through(kept, database, user_id, tmp_path, monkeypatch) as going:
        for each in (notes_run, source_files):
            monkeypatch.setattr(each, "get_settings", lambda: going.importing.desk.settings)
        yield going


async def said(desk: GoingThrough, card: dict[str, Any], option: int, about: str = "these notes") -> dict[str, Any]:
    """Your answer to who wrote them, and the part after it."""
    (question,) = [each for each in (await desk.part(card))["questions"] if about in each["title"]]
    done = await desk.write("POST", f"/api/imports/questions/{question['id']}/answer", {"option": option})
    assert done.status_code == 200, done.text
    return done.json()["value"]


async def taints(desk: GoingThrough, page: str) -> bool:
    """Whether a new chat that finds this page is tainted by it."""
    inner = desk.importing.desk.desk
    desk.models.models = [listed(each, "0.000004", "0.00002", context_length=200_000) for each in (LARGE, SMALL)]
    async with inner.database.transaction(user_id=inner.user) as session:
        await read_prices(session, inner.secrets)
    turns = Turns(inner.database, inner.secrets)
    app: Any = desk.importing.desk.api._transport  # noqa: SLF001 - its app
    app.app.state.turns = turns
    whole = desk.models.answers
    desk.models.answers = [calls("brain_read", page=page), says("Here it is.")]
    started = await desk.write("POST", "/api/chats", {"text": "What do my notes say?"})
    assert started.is_success, started.text
    await asyncio.wait_for(turns.idle(), 20)
    await turns.close()
    desk.models.answers = whole
    read = await desk.importing.desk.run("SELECT page FROM run_sources WHERE page IS NOT NULL ORDER BY id DESC LIMIT 1")
    assert read.scalar_one() == page
    return (await desk.importing.desk.run("SELECT tainted FROM chats ORDER BY id DESC LIMIT 1")).scalar_one()


def vault() -> dict[str, bytes]:
    """60 notes: with a header, a list of facts, code, links both ways, lines of Windows, and three from the web."""
    made: dict[str, str] = {}
    for number in range(57):
        after = (number + 1) % 57
        end = "\r\n" if number % 7 == 0 else "\n"
        lines = ["---", f"tags: [n{number}]", "---"] if number % 3 == 0 else []
        lines += [f"# Note {number}", "", f"Été {number}: « ça » costs €{number}, see [[Note {after}]].", ""]
        lines += ["```", f"[[Note {after}]] stays in code", "```", ""] if number % 5 == 0 else []
        lines += ["## Facts", f"- Fact {number} (you said, 2026-01-01)", f"- Bare {number}"] if number % 4 == 0 else []
        folder = "mine" if number % 2 == 0 else "theirs"
        made[f"{folder}/Note {number}.md"] = end.join(lines) + ("" if number % 6 == 0 else end)
    for number in range(3):
        top = f'---\nsource: "https://news.example.com/{number}"\n---\n'
        made[f"mine/Clip {number}.md"] = f"{top}Somebody wrote {number}.\n"
    return {path: text.encode() for path, text in made.items()}


def tidied(there: list[tuple[int, str]]) -> dict[str, Any]:
    """One is named anew, two are one, and one is left out: the rest are as they are."""
    number_of = {path.partition(" (")[0].rpartition("/")[2]: number for number, path in there}
    pages, out = [], []
    for number, path in there:
        name = path.partition(" (")[0].rpartition("/")[2]
        if name == "Note 2.md":
            pages.append(note(number, path, name="The boat", summary="All about the boat."))
        elif name == "Note 4.md" and "Note 6.md" in number_of:
            pages.append(note([number, number_of["Note 6.md"]], path))
        elif name == "Note 8.md":
            out.append({"of": number, "reason": "It is outdated"})
        elif name != "Note 6.md" or "Note 4.md" not in number_of:
            pages.append(note(number, path))
    return {"pages": pages, "left_out": out}


@pytest.mark.timeout(180)
async def test_a_vault_of_60_notes_is_whole_in_the_brain_and_undo_takes_it_all_back(
    desk: GoingThrough, data: Path
) -> None:
    desk.parts, desk.notes = {("mine/", "theirs/"): "notes"}, tidied
    before, commits, there = files(data), len(log(data)), vault()
    import_id = await desk.start(there)
    cards, changes, out = await desk.cards(), list[str](), dict[str, str]()
    assert len(cards) == 2
    for card in cards:
        asked = await desk.part(card)
        if all(path.startswith("theirs/") for each in asked["things"] for path in each["paths"]):
            await said(desk, card, THEY_DID)
        else:
            by_folder = (await said(desk, card, SOME))["questions"][1:]
            assert [each["title"] for each in by_folder] == ['Who wrote "mine"?', 'Who wrote "theirs"?']
            await said(desk, card, I_DID, '"mine"')
            await said(desk, card, THEY_DID, '"theirs"')
        out |= {
            path: each["why"] for each in asked["things"] if each["outcome"] == "left_out" for path in each["paths"]
        }
        changes.append(await desk.answer(card))
    assert out == {"mine/Note 8.md": "It is outdated"}
    assert len(log(data)) == commits + 2
    now = files(data)
    assert len(now) == 58
    # Every line of each, but for a link that follows its note
    lines = {line.rstrip(b"\r") for content in now.values() for line in content.split(b"\n")}
    starts = tuple(lines)
    for path, content in there.items():
        for line in (each.rstrip(b"\r") for each in content.split(b"\n") if path not in out):
            if b"see [[" in line:
                line = line.replace(b"[[Note 2]]", b"[[The boat|Note 2]]").replace(b"[[Note 6]]", b"[[Note 4|Note 6]]")  # noqa: PLW2901
            # How a fact is known may come after it
            assert line in lines or any(each.startswith(line + b" (claimed by ") for each in starts), (path, line)
    pages = {each: await desk.get(f"/api/brain/page?path={each}") for each in ("notes/Note 1.md", "notes/Note 5.md")}
    assert [each["path"] for each in pages["notes/Note 1.md"]["links"]] == ["notes/The boat.md"]
    assert [each["path"] for each in pages["notes/Note 5.md"]["links"]] == ["notes/Note 4.md"]
    claimed = {path for path, content in now.items() if b"(claimed by " in content}
    theirs = {f"notes/{Path(each).name}" for each in there if each.startswith("theirs/")}
    assert claimed == theirs | {f"notes/Clip {number}.md" for number in range(3)}
    assert b"Somebody wrote 0.\n\nFrom news.example.com (claimed by news.example.com, " in now["notes/Clip 0.md"]
    assert not await taints(desk, "notes/Note 10.md")
    assert await taints(desk, "notes/Note 11.md")
    assert await taints(desk, "notes/Clip 1.md")
    for change in reversed(changes):
        undone = await desk.write("POST", f"/api/activity/{change}/undo", {})
        assert undone.status_code == 200, undone.text
    assert files(data) == before
    assert await desk.decided(import_id) == {None: 60}


async def test_a_reworded_line_is_refused_and_the_note_then_comes_over_as_it_is(desk: GoingThrough, data: Path) -> None:
    text = "Marta prefers calls.\nShe is away in May.\n"
    desk.parts = {("Marta.md",): "notes"}
    desk.notes = lambda there: {
        "pages": [note(*there[0], page="person", text="Marta likes calls.\nShe is away in May.\n")]
    }
    await desk.start({"Marta.md": text.encode()})
    # Asked for again once, with the line that was made up
    assert len(desk.told) == 2
    assert "Marta likes calls." in desk.told[1]
    (card,) = await desk.cards()
    await said(desk, card, I_DID)
    await desk.answer(card)
    page = files(data)["people/Marta.md"].decode()
    assert page.endswith(f"---\n{text}")
    names = await desk.importing.desk.run("SELECT name FROM people")
    assert names.scalars().all() == ["Marta"]


async def test_a_page_that_is_there_gets_only_what_is_new(desk: GoingThrough, data: Path) -> None:
    there = "A client.\n\n## Facts\n- Pays late (worked out, 2026-12-01)\n\n## History\n- Signed\n"
    made = await desk.write("POST", "/api/brain/pages", {"kind": "company", "name": "Contoso", "text": there})
    assert made.status_code == 200, made.text
    before = files(data)["companies/Contoso.md"].decode().splitlines()
    new = "They moved to Porto.\n\n## Facts\n- Pays late\n- Closed in August\n"
    desk.parts = {("Contoso.md",): "notes"}
    desk.notes = lambda told: {"pages": [note(*each, page="company", summary="A client in Porto") for each in told]}
    await desk.start({"Contoso.md": new.encode()})
    (card,) = await desk.cards()
    assert (await said(desk, card, I_DID))["things"][0]["page"] == "companies/Contoso.md"
    await desk.answer(card)
    after = files(data)["companies/Contoso.md"].decode().splitlines()
    added = ["They moved to Porto.", "", "- Closed in August"]
    left = iter(after)
    assert all(line in left for line in before)
    assert sorted(after) == sorted([*before, *added])


async def test_a_long_note_whose_start_seemed_to_give_orders_stays_a_claim(
    desk: GoingThrough, database: Database, user_id: UUID
) -> None:
    text = "A line of a long note.\n" * 2_000
    # What the reader is shown of it is checked by itself
    start = text[:8_000]
    async with database.transaction(user_id=user_id) as session:
        card = await warn(session, FoundIn(place="import", id=user_id, name="Long.md"), "A line", [start])
        assert card is not None
        await execute(session, AnswerWarning(decision_id=card.id, read=True), actor=Actor.YOU)
    desk.parts = {("Long.md",): "notes"}
    await desk.start({"Long.md": text.encode()})
    (part,) = [await desk.part(each) for each in await desk.cards()]
    assert part["questions"] == []
    assert [each["becomes"]["claimed_by"] for each in part["things"]] == ["Old notes"]


async def test_a_core_fact_is_added_only_by_its_own_yes(desk: GoingThrough, data: Path) -> None:
    desk.parts = {("me.md",): "notes"}
    lines = ["Speaks French", "Lives in Porto"]
    core = [{"of": 0, "line": each, "why": "Most chats need it"} for each in lines]
    desk.notes = lambda there: {"pages": [note(*there[0])], "core": core}
    await desk.start({"me.md": b"I speak French and live in Porto."})
    (card,) = await desk.cards()
    facts = [each for each in (await desk.part(card))["things"] if each["becomes"]["kind"] == "core"]
    assert [each["outcome"] for each in facts] == ["skipped", "skipped"]
    yes = await desk.write("PUT", f"/api/imports/things/{facts[1]['id']}/skipped", {"skipped": False})
    assert yes.status_code == 200, yes.text
    await desk.answer(card)
    page = files(data)["Core facts.md"].decode()
    assert "- Lives in Porto (you said, " in page
    assert "French" not in page


async def test_pictures_are_kept_as_sources_and_links_reach_notes_of_a_later_part(
    desk: GoingThrough, data: Path
) -> None:
    desk.parts, desk.left_out = {("a/",): "notes", ("b/",): "notes"}, ("files/",)
    desk.notes = lambda there: {
        "pages": [note(*each, name="The harbour" if "Port" in each[1] else "Trip") for each in there]
    }
    trip = b"![[map.png]]\nSee [[Port]] and [the port](../b/Port.md).\n"
    await desk.start({"a/Trip.md": trip, "b/Port.md": b"Deep.\n", "files/map.png": PNG, "files/other.png": PNG + b"2"})
    first, second = await desk.cards()
    # It goes with the note that shows it, though its folder was left out
    kinds = [each["becomes"]["kind"] for each in (await desk.part(first))["things"]]
    assert kinds == ["note", "file"]
    await desk.answer(first)
    (source,) = (await desk.importing.desk.run("SELECT id FROM sources")).scalars()
    assert f"- [map.png](/sources/{source})\n" in files(data)["notes/Trip.md"].decode()
    before = files(data)
    change = await desk.answer(second)
    page = files(data)["notes/Trip.md"].decode()
    assert page.startswith("![[map.png]]\nSee [[The harbour|Port]] and [[The harbour|the port]].\n")
    undone = await desk.write("POST", f"/api/activity/{change}/undo", {})
    assert undone.status_code == 200, undone.text
    assert files(data) == before


async def test_a_later_part_changes_no_line_you_had(desk: GoingThrough, data: Path) -> None:
    yours = "Ask at [[Port]] or [there](Port.md).\n"
    made = await desk.write("POST", "/api/brain/pages", {"kind": "note", "name": "Trip", "text": yours})
    assert made.status_code == 200, made.text
    desk.parts = {("a/",): "notes", ("b/",): "notes"}
    desk.notes = lambda there: {
        "pages": [note(*each, name="The harbour" if "Port" in each[1] else "Trip") for each in there]
    }
    await desk.start({"a/Trip.md": b"We sail from [[Port]].\n", "b/Port.md": b"Deep.\n"})
    for card in await desk.cards():
        await desk.answer(card)
    page = files(data)["notes/Trip.md"].decode()
    assert yours in page
    assert "We sail from [[The harbour|Port]].\n" in page


async def test_each_row_of_a_table_is_a_note_with_links_of_its_own(desk: GoingThrough, data: Path) -> None:
    table = b"title,text\nBoat,See [[Port]]\nCrew,Ask [[Boat]] or [[Port]]\nSails,Two\n"
    desk.parts = {("a.csv",): "notes", ("b/",): "notes"}
    names = ["Boat", "Crew", "Sails"]
    desk.notes = lambda there: {
        "pages": [note(*each, name="The harbour" if "Port" in each[1] else names[each[0]]) for each in there]
    }
    import_id = await desk.start({"a.csv": table, "b/Port.md": b"Deep.\n"})
    for card in await desk.cards():
        await desk.answer(card)
    now = {path: content.decode() for path, content in files(data).items()}
    assert "text: See [[The harbour|Port]]\n" in now["notes/Boat.md"]
    assert "text: Ask [[Boat]] or [[The harbour|Port]]\n" in now["notes/Crew.md"]
    assert "text: Two\n" in now["notes/Sails.md"]
    assert await desk.decided(import_id) == {"kept": 4}
