"""
The notes of a part gone through (features §4b, tech §4.8): what each becomes, by the reader, in the notes' own words.

The run is the part's (`part_run`): tainted, with no tools. A note the reader can't put on a page without changing it
comes over as it is, and so does one it gives no usable answer about.
"""

from collections.abc import Callable, Collection, Mapping, Sequence
from pathlib import PurePosixPath
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import select

from jess.commands.brain.core import core_facts
from jess.commands.brain.keeping import names_core_facts
from jess.commands.brain.loaded import Pages, pages_now
from jess.commands.brain.paths import CORE_FACTS, PageKind, kind_of, name_of
from jess.commands.brain.recorded import CORE_FACTS_CAP
from jess.commands.costs.ledger import Purpose
from jess.commands.importing.becoming import (
    HELD,
    LONGEST,
    TOO_LONG,
    UNREAD,
    FileBecomes,
    NewThing,
    NoteBecomes,
    Outcome,
    left_out,
)
from jess.commands.importing.notes_files import clipped_from, is_file, note_name, note_text
from jess.commands.importing.notes_said import (
    Note,
    NotesSaid,
    as_it_is,
    notes_as_things,
    pages_problem,
    reworded,
    says_something,
)
from jess.commands.importing.reading import beside
from jess.commands.imports.folder import Dumps
from jess.commands.injection.checked import Verdict, once_held
from jess.commands.models.roles import Role
from jess.db.brain_models import BrainPage
from jess.db.import_models import ImportPiece
from jess.db.user import require_user
from jess.settings import get_settings

if TYPE_CHECKING:
    # `jess.ai` and the agents use the commands, and the part's run this
    from jess.commands.importing.part_run import PartAtWork
    from jess.outside.gate import Gate

# In characters: one call's, and what is shown of a note too long to be shown whole
_AT_ONCE, _START = 40_000, 8_000
_MEGABYTE, _NAMES = 1024 * 1024, 300
_AS_IT_IS = "It comes over as it is: I couldn't tidy it without changing its words"
_LONG = "It comes over as it is: it is too long to tidy"
_EMPTY = "There is nothing in it"
_SECRET = "There is a key or a password in it, so I don't keep a copy"  # noqa: S105 - words
_TOO_LARGE = "This file is larger than those I keep"
_KEPT = "I keep it with your files, linked from the notes that show it"
_GONE = "You deleted its page in Jess since the last import"


async def go_through_notes(this: PartAtWork, texts: Mapping[UUID, str | None]) -> list[NewThing]:
    from jess.outside.gate import Gate  # noqa: PLC0415 - as above

    out = [_file(this, each) for each in this.pieces if is_file(each)]
    notes, gate = list[Note](), Gate(this.held)
    said: dict[UUID, str] = {}
    for each in this.pieces:
        if is_file(each):
            continue
        text = note_text(each, texts[each.id] or "") if texts[each.id] else ""
        if texts[each.id] is None or len(text) > LONGEST or not says_something(text):
            why = UNREAD if texts[each.id] is None else TOO_LONG if len(text) > LONGEST else _EMPTY
            out.append(left_out([each.id], why))
        else:
            said[each.id] = text
    held = await _held(this, gate, said)
    async with this.held.record.transaction() as session:
        # The start of a long one is checked by itself too, as the reader sees it
        stopped = await once_held(session, [part for text in said.values() for part in (text, _shown(text))])
    for each in this.pieces:
        if each.id in held:
            out.append(left_out([each.id], HELD))
        elif (text := said.get(each.id)) is not None:
            claimed_by = clipped_from(text) or (this.row.source if stopped & {text, _shown(text)} else None)
            name = note_name(each, texts[each.id] or "")
            name = f"{name} (note)" if names_core_facts(name) else name
            notes.append(Note(each.id, name, text, claimed_by, long=_is_long(text)))
    things = list[NewThing]()
    for some in _batches(notes):
        things += await _read_all(this, gate, some, things)
    return await _with_their_pages(this, _in_order([*things, *out]))


def _in_order(things: Sequence[NewThing]) -> list[NewThing]:
    """Pages, then files, then what may be a core fact, then what is left out."""

    def rank(thing: NewThing) -> int:
        kind = None if thing.becomes is None else thing.becomes.kind
        return {"note": 0, "file": 1, "core": 2}.get(kind or "", 3)

    return sorted(things, key=rank)


async def _held(this: PartAtWork, gate: Gate, said: Mapping[UUID, str]) -> set[UUID]:
    """Those that seem to give orders: each is checked whole, also one the reader sees only the start of."""
    from jess.outside.reader import UncheckedError  # noqa: PLC0415 - as above

    found_in = {each.id: this.found_in(each) for each in this.pieces if each.id in said}
    by_place = dict[object, list[str]]()
    for piece_id, text in said.items():
        by_place.setdefault(found_in[piece_id], []).append(text)
    known = await gate.verdicts(by_place)  # pyright: ignore[reportArgumentType] - places, as `found_in` gives them
    if Verdict.UNCHECKED in known.values():
        raise gate.stopped or UncheckedError
    return {piece_id for piece_id, place in found_in.items() if known[place] is Verdict.HELD}


def _is_long(text: str) -> bool:
    return len(text) > _AT_ONCE


def _shown(text: str) -> str:
    """What the reader sees of it."""
    return text[:_START] if _is_long(text) else text


def _batches(notes: Sequence[Note]) -> list[list[Note]]:
    found, size = list[list[Note]](), 0
    for each in notes:
        if not found or size + len(_shown(each.text)) > _AT_ONCE:
            found.append([])
            size = 0
        found[-1].append(each)
        size += len(_shown(each.text))
    return found


async def _read_all(this: PartAtWork, gate: Gate, some: list[Note], before: Sequence[NewThing]) -> list[NewThing]:
    """In one call, or in several when there is more in them than one answer holds."""
    from jess.ai.failures import AnswerCutError, InvalidOutputError  # noqa: PLC0415 - as above

    try:
        return await _read(this, gate, some, before)
    except AnswerCutError, InvalidOutputError:
        if len(some) == 1:
            return [as_it_is(some[0], _LONG if some[0].long else _AS_IT_IS)]
    half = len(some) // 2
    first = await _read_all(this, gate, some[:half], before)
    return [*first, *await _read_all(this, gate, some[half:], [*before, *first])]


async def _read(this: PartAtWork, gate: Gate, some: Sequence[Note], before: Sequence[NewThing]) -> list[NewThing]:
    from jess.agents.prompts import prompt  # noqa: PLC0415 - as above
    from jess.ai.client import ModelCalls  # noqa: PLC0415
    from jess.outside.reader import Material, UncheckedError, read_several  # noqa: PLC0415
    from jess.tools.loaded import CORE_LOADED, Loaded, record_sources  # noqa: PLC0415

    piece_of = {each.id: each for each in this.pieces}
    materials = [
        Material(this.found_in(piece := piece_of[each.piece_id]), f"{piece.path}{_told_of(each)}", _shown(each.text))
        for each in some
    ]
    async with this.held.record.transaction() as session:
        user_id, pages, core = await require_user(session), await pages_now(session), await core_facts(session)
        await record_sources(session, this.held.id, Loaded(pages=dict(CORE_LOADED), untrusted=True))
    taken = sum(len(each.becomes.line) + 30 for each in before if each.becomes and each.becomes.kind == "core")
    room = CORE_FACTS_CAP - len(pages.page(CORE_FACTS).text) - taken
    told = [await beside(gate, this.row, this.now), _known_pages(pages), core or "", _room(room)]
    model = await ModelCalls(this.held.record.database, this.held.client).model(
        user_id, Purpose(Role.CLASSIFIER, run_id=this.held.id)
    )
    instructions = "\n\n".join(each for each in (prompt("import-notes", this.name), this.told) if each)
    notes, wrong = dict(enumerate(some)), _asks_once(dict(enumerate(some)), room)
    said, verdicts = await read_several(
        this.held, model, instructions, materials, NotesSaid, beside="\n\n".join(filter(None, told)), problem=wrong
    )
    if Verdict.UNCHECKED in verdicts:
        raise UncheckedError
    # The start of a long one may seem to give orders when all of it didn't
    held = [left_out([note.piece_id], HELD) for note, each in zip(some, verdicts, strict=True) if each is Verdict.HELD]
    return [*(notes_as_things(said, notes) if said else []), *held]


def _asks_once(notes: Mapping[int, Note], room: int) -> Callable[[NotesSaid, Collection[int]], str | None]:
    """Words that were changed are asked for again once. After that, code takes the notes as they are."""
    asked = False

    def wrong(said: NotesSaid, shown: Collection[int]) -> str | None:
        nonlocal asked
        if (found := pages_problem(said, {each: notes[each] for each in shown}, room)) or asked:
            return found
        asked = True
        lines = [f'"{each.name}": {what}' for each in said.pages if (what := reworded(each, notes))]
        return "\n".join(lines) or None

    return wrong


def _told_of(note: Note) -> str:
    if note.long:
        return " (its start: it is too long to show whole, so leave `text` null)"
    return " (someone else's: it has a page of its own)" if note.claimed_by else ""


def _room(room: int) -> str:
    return f"The core facts have room for {max(room, 0)} more characters."


def _known_pages(pages: Pages) -> str:
    """The names of those there are, but for names someone else gave."""
    lines = []
    for kind in (PageKind.PERSON, PageKind.COMPANY, PageKind.PROJECT, PageKind.NOTE):
        mine = [path for path in pages.content if kind_of(path) is kind and path not in pages.named_outside]
        if mine:
            lines.append(f"- {kind}: {'; '.join(name_of(path) for path in mine[:_NAMES])}")
    return "\n".join(["# The pages there are", *(lines or ["None yet."])])


def _file(this: PartAtWork, piece: ImportPiece) -> NewThing:
    if piece.secrets:
        return left_out([piece.id], _SECRET)
    path = Dumps.configured().of(this.row.id).file(piece.file)
    if path.is_file() and path.stat().st_size > get_settings().sources.max_file_mb * _MEGABYTE:
        return left_out([piece.id], _TOO_LARGE)
    name = PurePosixPath(piece.path).name
    # A file's name as the sources keep one: its end says what it is
    becomes = FileBecomes(name=name if len(name) <= 200 else name[-200:])  # noqa: PLR2004 - within what they hold
    return NewThing(piece_ids=(piece.id,), becomes=becomes, why=_KEPT, outcome=Outcome.PROPOSED)


async def _with_their_pages(this: PartAtWork, things: Sequence[NewThing]) -> list[NewThing]:
    """A note that changed since an earlier import goes to the page it became, unless you deleted that."""
    became = {each.id: UUID(each.became_ref) for each in this.pieces if each.became_kind == "page" and each.became_ref}
    async with this.held.record.transaction() as session:
        query = select(BrainPage.id).where(BrainPage.id.in_(became.values()))
        there = set((await session.execute(query)).scalars())
    found = []
    for each in things:
        pages = [became[piece_id] for piece_id in each.piece_ids if piece_id in became]
        if not isinstance(each.becomes, NoteBecomes) or not pages:
            found.append(each)
        elif page_id := next((page for page in pages if page in there), None):
            becomes = each.becomes.model_copy(update={"page_id": page_id})
            found.append(each.model_copy(update={"becomes": becomes}))
        else:
            found.append(each.model_copy(update={"outcome": Outcome.SKIPPED, "why": _GONE}))
    return found
