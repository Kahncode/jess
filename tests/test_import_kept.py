"""What was read of an app so far, on the disk (tech §4.8): cut at any moment, and named by whoever writes in the app."""

import json
from pathlib import Path
from uuid import UUID

import pytest

from jess.commands.from_apps.kept import Fetched
from jess.commands.imports.folder import Dump


@pytest.fixture
def dump(tmp_path: Path) -> Dump:
    return Dump(tmp_path / "ce que j'apporte à Jess", UUID(int=1))


def note(thing_id: str, path: str, text: str = "Words") -> dict[str, str]:
    return {"kind": "notes", "id": thing_id, "path": path, "text": text}


def test_a_line_cut_with_its_process_is_as_if_it_never_came(dump: Dump) -> None:
    fetched = Fetched(dump)
    fetched.keep([note("1", "a.md")], [{"place": "2"}])
    for name in ("things.jsonl", "index.jsonl"):
        with (fetched.root / name).open("a") as file:
            file.write('{"kind": "notes", "id": "2", "pa')
    index = fetched.index()
    assert (list(index.kept), index.place) == ([("notes", "1")], "2")
    fetched.keep([note("2", "b.md")])
    assert [each.external_id for each in fetched.make_dump()] == ["1", "2"]


def test_names_from_the_app_stay_inside_and_apart_and_the_last_reading_wins(dump: Dump) -> None:
    fetched = Fetched(dump)
    fetched.keep([note("1", "../../key"), note("2", "Plan.md"), note("3", "plan.md"), note("2", "Plan.md", "Newer")])
    made = {each.external_id: each for each in fetched.make_dump()}
    assert [each.name for each in made.values()] == ["notes/key", "notes/Plan.md", "notes/plan (2).md"]
    assert (dump.added / str(made["2"].number)).read_text() == "Newer"


def test_a_row_keeps_its_id_whatever_its_fields_say(dump: Dump) -> None:
    fetched = Fetched(dump)
    fetched.keep([{"kind": "tasks", "id": "7", "fields": {"ID": "other", "name": "Paint"}}], [])
    (table,) = fetched.make_dump()
    assert json.loads((dump.added / str(table.number)).read_text()) == [{"id": "7", "name": "Paint"}]


def test_another_version_of_the_script_starts_from_nothing(dump: Dump) -> None:
    fetched = Fetched(dump)
    fetched.starts("one")
    fetched.keep([note("1", "a.md")])
    fetched.starts("one")
    assert len(fetched.index().kept) == 1
    fetched.starts("two")
    assert not fetched.index().kept
