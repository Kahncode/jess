"""
What your yes to a part of notes makes (features §4b): pages of the brain, in one commit and one undo.

A note becomes a page, or what is new in it is added to the one there is. Whose words it is comes from your answer
alone. The links between notes lead where they did, whatever part a note came with and whatever its page is named.
"""

import asyncio
import uuid
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.adding import claimed, claimed_facts, closed, said_of_all, with_note, with_summary
from jess.commands.brain.identity import with_id
from jess.commands.brain.keeping import page_named
from jess.commands.brain.known import Confidence, Fact, Known
from jess.commands.brain.named import has_row, without_page
from jess.commands.brain.page import Page
from jess.commands.brain.paths import CORE_FACTS, PageKind, link_to, new_path, resolve, same_name
from jess.commands.brain.recorded import brain_files, in_files, today, write_pages
from jess.commands.importing.authors import written_by_you
from jess.commands.importing.becoming import AnyBecomes, CoreBecomes, FileBecomes, NoteBecomes
from jess.commands.importing.links import Places, followed, leads_nowhere, with_files
from jess.commands.imports.content import piece_file
from jess.commands.imports.deciding import Became
from jess.commands.imports.views import get_import
from jess.commands.sources.adding import add_source
from jess.db.brain_models import BrainPage
from jess.db.import_models import ImportPiece
from jess.db.import_part_models import ImportPart, ImportThing

type _Made = Sequence[tuple[ImportThing, AnyBecomes]]


@dataclass
class _Brain:
    """Its pages as they were, and as they are from now on."""

    was: Mapping[str, bytes]
    now: dict[str, Page] = field(default_factory=dict)

    def page(self, path: str) -> Page | None:
        if path in self.now:
            return self.now[path]
        return Page.read(self.was[path]) if path in self.was else None


@dataclass(frozen=True)
class _Note:
    path: str
    becomes: NoteBecomes
    piece_ids: Sequence[UUID]


async def keep_notes(session: AsyncSession, part: ImportPart, made: _Made) -> dict[UUID, list[Became]]:
    files = {
        thing.id: (thing.piece_ids[0], await _keep_file(session, part, thing.piece_ids[0]))
        for thing, each in made
        if isinstance(each, FileBecomes)
    }
    brain = _Brain(await in_files(brain_files(session).pages))
    notes = await _notes(session, brain, made)
    where = await _where(session, part, list(notes.values()), dict(files.values()))
    # Every page there will be: a link may be to a note that comes after it
    after = [*{**brain.was, **{note.path: None for note in notes.values()}}]
    yours, source = await written_by_you(session, part.id), (await get_import(session, part.import_id)).source
    on = await today(session)
    for thing_id, note in notes.items():
        before = brain.page(note.path)
        _add(brain, note, _as_written(note, where, after), _whose(note, yours, source), (on, after, where))
        await _note_waiting(session, thing_id, _waiting(brain.now[note.path], before, note.path, after))
    await _mend(session, part, brain, where, after)
    _add_core(brain, [each.line for _, each in made if isinstance(each, CoreBecomes)], on)
    pages = {path: (brain.was.get(path), page) for path, page in brain.now.items()}
    await write_pages(session, pages, f'Kept "{part.title}" from an import')
    query = select(BrainPage.path, BrainPage.id).where(BrainPage.path.in_([note.path for note in notes.values()]))
    ids = {path: page_id for path, page_id in await session.execute(query)}  # noqa: C416 - typed rows
    became = {
        thing_id: [Became(kind="page", id=ids[note.path])] * len(note.piece_ids) for thing_id, note in notes.items()
    }
    return became | {thing_id: [Became(kind="source", id=source_id)] for thing_id, (_, source_id) in files.items()}


async def _notes(session: AsyncSession, brain: _Brain, made: _Made) -> dict[UUID, _Note]:
    """By thing, each with the page it goes on."""
    taken, found = set(brain.was), dict[UUID, _Note]()
    for thing, each in made:
        if isinstance(each, NoteBecomes):
            found[thing.id] = _Note(await page_for(session, each, taken), each, thing.piece_ids)
            taken.add(found[thing.id].path)
    return found


async def _keep_file(session: AsyncSession, part: ImportPart, piece_id: UUID) -> UUID:
    """The source of it, one however many notes show it. Undo leaves it there, as any file you add."""
    path, name = await piece_file(session, part.import_id, piece_id)
    return (await add_source(session, name[-200:], await asyncio.to_thread(path.read_bytes), None)).id


async def page_for(session: AsyncSession, note: NoteBecomes, taken: Collection[str]) -> str:
    """The page an earlier import made of it, the one of its name, or a new one."""
    if note.page_id is not None:
        query = select(BrainPage.path).where(BrainPage.id == note.page_id)
        if (path := (await session.execute(query)).scalar_one_or_none()) is not None:
            return path
    there = page_named(note.page, note.name, taken)
    if note.page is PageKind.PERSON and len(await without_page(session, note.name)) + (there is not None) > 1:
        # Several people have the name: whose it is isn't guessed
        there = page_named(PageKind.NOTE, note.name, taken)
        return there or new_path(PageKind.NOTE, note.name)
    if there is not None:
        return there
    path = new_path(note.page, note.name)
    return next((each for each in taken if same_name(each) == same_name(path)), path)


@dataclass(frozen=True)
class _Where:
    """What this import's notes and files are now: those of this part, and those kept before."""

    # The page of each note, and the address and name of each file
    pages: Places[str]
    files: Places[tuple[str, str]]
    # Of the files, those kept with this part
    new_files: Places[tuple[str, str]]
    # By page, where its notes were: for the rows of a table, the table
    paths_of: Mapping[str, list[str]]
    # The page of each note kept before, by its piece
    kept_on: Mapping[UUID, str]


async def _where(
    session: AsyncSession, part: ImportPart, notes: Sequence[_Note], new_files: Mapping[UUID, UUID]
) -> _Where:
    """`new_files`: by piece, the source that keeps it."""
    piece = ImportPiece
    here = {piece_id: note.path for note in notes for piece_id in note.piece_ids}
    kept_before = piece.became_kind.in_(["page", "source"]) & piece.became_ref.is_not(None)
    query = select(piece.id, piece.path, piece.row_number, piece.became_kind, piece.became_ref).where(
        piece.import_id == part.import_id, kept_before | piece.id.in_([*here, *new_files])
    )
    rows = (await session.execute(query.order_by(piece.id))).all()
    named = await session.execute(select(BrainPage.id, BrainPage.path))
    page_of = {str(page_id): path for page_id, path in named}
    kept_on = {each.id: page_of[each.became_ref] for each in rows if each.became_ref in page_of}
    page_by_piece = kept_on | here
    pages, paths_of = dict[str, str](), dict[str, list[str]]()
    for each in rows:
        if (page := page_by_piece.get(each.id)) is None:
            continue
        paths = paths_of.setdefault(page, [])
        if each.path not in paths:
            paths.append(each.path)
        # The rows of a table share its path, so it names none of them
        if each.row_number is None:
            pages[each.path] = page
    new = {each.path: _file_link(each.path, new_files[each.id]) for each in rows if each.id in new_files}
    kept = {each.path: _file_link(each.path, each.became_ref) for each in rows if each.became_kind == "source"}
    return _Where(Places.of(pages), Places.of(kept | new), Places.of(new), paths_of, kept_on)


def _file_link(path: str, source_id: UUID | str) -> tuple[str, str]:
    """Its address in the app (web/src/routes/sources/data.ts), and its name."""
    return f"/sources/{source_id}", path.rpartition("/")[2]


def _whose(note: _Note, yours: set[UUID], source: str) -> str | None:
    """Whose claim it is. None: yours, as you said of every note it is made of."""
    if note.becomes.claimed_by is not None:
        return note.becomes.claimed_by
    return None if yours.issuperset(note.piece_ids) else source


def _as_written(note: _Note, where: _Where, after: Sequence[str]) -> Page:
    """The note's own lines, its links leading to what they name by the names that has here."""

    def leads(name: str, dead: bool) -> str | None:  # noqa: FBT001 - as `Leads` has it
        found = next((page for path in where.paths_of[note.path] if (page := where.pages.find(name, path))), None)
        if found is None or (not dead and resolve(name, note.path, after) == found):
            return None
        return link_to(found, note.path, after)

    return followed(with_id(Page.of(note.becomes.text), None), leads)


def _add(brain: _Brain, note: _Note, page: Page, by: str | None, day_paths: tuple[date, Sequence[str], _Where]) -> None:
    """The note on its page: a new one, or what is new in it at the end of the one there is."""
    on, after, where = day_paths
    there = brain.page(note.path)
    page = closed(page)
    if by is not None and not (there is not None and said_of_all(there, by)):
        page = claimed(page, by, on)
    elif by is not None:
        page = claimed_facts(page, by, on)
    page = with_files(page, where.paths_of[note.path], where.files)
    if there is not None:
        brain.now[note.path] = with_note(there, page, by_line=note.becomes.page_id is not None)
        return
    if has_row(note.path):
        page = with_id(page, uuid.uuid7())
    page = with_summary(page, note.becomes.summary)
    linked = {resolve(link, note.path, after) for link in page.links} | {note.path, None}
    for name in note.becomes.links:
        if (leads := resolve(name, note.path, after)) not in linked:
            page = page.with_link(link_to(str(leads), note.path, after))
            linked.add(leads)
    brain.now[note.path] = Page.of(page.text)


def _waiting(page: Page, before: Page | None, path: str, after: Sequence[str]) -> list[str]:
    """
    The lines a note added whose links lead to no page yet: a later part may bring it, and changes these alone.

    One that the page had already, the very same, is yours to change.
    """
    were = {line.rstrip() for line in before.lines} if before else set[str]()
    found: dict[str, None] = {}

    def look(line: str) -> str:
        said = line.rstrip()
        if said not in were and leads_nowhere(said, lambda name: _leads(name, path, after)):
            found[said] = None
        return line

    page.changing_lines(look)
    return list(found)


async def _note_waiting(session: AsyncSession, thing_id: UUID, lines: Sequence[str]) -> None:
    values = {"waiting_lines": list(lines) or None}
    await session.execute(update(ImportThing).where(ImportThing.id == thing_id).values(**values))


async def _mend(session: AsyncSession, part: ImportPart, brain: _Brain, where: _Where, after: Sequence[str]) -> None:
    """The pages kept with earlier parts: their links to notes that are here only now, and the files kept with this one."""
    query = (
        select(ImportThing.id, ImportThing.piece_ids, ImportThing.waiting_lines)
        .join(ImportPart, ImportPart.id == ImportThing.part_id)
        .where(ImportPart.import_id == part.import_id, ImportPart.id != part.id, ImportThing.waiting_lines.is_not(None))
        .order_by(ImportThing.id)
    )
    for thing_id, piece_ids, waiting in await session.execute(query):
        path = next((where.kept_on[each] for each in piece_ids if each in where.kept_on), None)
        if path is None or (page := brain.page(path)) is None:
            continue
        now = {line: _mended(line, path, where, after) for line in waiting or ()}
        if all(line == new for line, new in now.items()):
            continue
        brain.now[path] = page.changing_lines(lambda line, now=now: _with_words(line, now.get(line.rstrip())))
        left = [new for new in now.values() if leads_nowhere(new, lambda name, path=path: _leads(name, path, after))]
        await _note_waiting(session, thing_id, left)
    for path, paths in where.paths_of.items():
        if (page := brain.page(path)) is not None and (shown := with_files(page, paths, where.new_files)) != page:
            brain.now[path] = shown


def _leads(name: str, path: str, after: Sequence[str]) -> bool:
    return resolve(name, path, after) is not None


def _with_words(line: str, words: str | None) -> str:
    return line if words is None else f"{words}{line[len(line.rstrip()) :]}"


def _mended(line: str, page_path: str, where: _Where, after: Sequence[str]) -> str:
    def leads(name: str, dead: bool) -> str | None:  # noqa: FBT001 - as `Leads` has it
        if not dead and _leads(name, page_path, after):
            return None
        found = next((there for path in where.paths_of[page_path] if (there := where.pages.find(name, path))), None)
        return None if found is None else link_to(found, page_path, after)

    return followed(Page.of(line), leads).text


def _add_core(brain: _Brain, lines: Sequence[str], on: date) -> None:
    """Each by a yes of its own, so something you said."""
    page = before = brain.page(CORE_FACTS) or Page.of("")
    for each in lines:
        page = page.with_fact(Fact(each, Known(Confidence.STATED, on=on)))
    if page != before:
        brain.now[CORE_FACTS] = page
