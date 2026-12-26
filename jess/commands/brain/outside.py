"""What changed in the brain's files on the server by hand, as `settle` records it (tech §6.2). Blocking."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from uuid import UUID, uuid7

from jess.commands.brain.files import BrainFiles, version_of
from jess.commands.brain.identity import id_of, with_id
from jess.commands.brain.known import Confidence, Known
from jess.commands.brain.named import has_row, moved
from jess.commands.brain.page import Page
from jess.data_repo import Area


@dataclass(frozen=True)
class Recorded:
    """A page's row."""

    id: UUID
    version: str


@dataclass(frozen=True)
class Outside:
    # Every page as it is on the disk
    found: dict[str, bytes]
    # Those to write, as they are from now on
    edited: dict[str, bytes]
    # Where each page that was renamed is now, with where it was
    renamed: dict[str, str]
    # Each page's row, one to add included
    ids: dict[str, UUID]


def look(files: BrainFiles, rows: Mapping[str, Recorded], on: date) -> Outside:
    committed, found = files.repo.committed(Area.BRAIN), files.pages()
    gone = {path: row for path, row in rows.items() if path not in found}
    # After a restore, the database may be newer than the files: what the page was is in no commit then
    held = files.repo.contents([row.version for row in gone.values()])
    were = {path: held[row.version] for path, row in gone.items() if row.version in held}
    new = {path: content for path, content in found.items() if path not in rows}
    renamed = moved({path: row.id for path, row in gone.items()}, were, new)
    ids = {path: rows[renamed.get(path, path)].id if path in rows or path in renamed else uuid7() for path in found}

    def before(path: str) -> bytes:
        was = renamed.get(path, path)
        if was in were:
            return were[was]
        there = next((each for each in (was, path) if each in committed), None)
        return b"" if there is None else files.repo.content(committed[there])

    edited: dict[str, bytes] = {}
    for path, content in found.items():
        page = Page.read(content)
        if committed.get(path) != version_of(content):
            said = Known(Confidence.STATED, on=on)
            page = page.with_new_facts_known(Page.read(before(path)), lambda _, said=said: said)
            edited[path] = page.content()
        # A new page gets its id, and a copy of another one its own
        if has_row(path) and (path not in committed or id_of(page) is not None) and id_of(page) != ids[path]:
            edited[path] = with_id(page, ids[path]).content()
    return Outside(found, edited, renamed, ids)
