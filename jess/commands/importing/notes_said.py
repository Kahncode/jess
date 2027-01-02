"""
What the reader says of the notes of a part (features §4b, tech §4.8), and what code makes of it.

It says which notes are one page, whose, and what is left out. The words stay the notes' own: a page is put together
from their very lines, so one that is missing, reworded or made up is found, and the note then comes over as it was.
"""

import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from jess.commands.brain.adding import with_note
from jess.commands.brain.entries import line_break
from jess.commands.brain.keeping import names_core_facts
from jess.commands.brain.page import FACTS, Page
from jess.commands.brain.paths import PageKind, plain_name, same_name
from jess.commands.importing.becoming import (
    MOST_THINGS,
    CoreBecomes,
    LeftLines,
    NewThing,
    NoteBecomes,
    Outcome,
    Why,
    left_out,
)
from jess.commands.importing.said import LeftOutSaid, unsaid
from jess.commands.mail_sorting.reading import storable
from jess.outside.markers import neutral

type Folder = Literal[PageKind.PERSON, PageKind.COMPANY, PageKind.PROJECT, PageKind.NOTE]
_Number = Annotated[int, Field(ge=0)]
_TOLD, _LINE = 10, 120
_WORDS = re.compile(r"\w")


class _Said(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CutSaid(_Said):
    # Whole lines, copied
    lines: Annotated[str, BeforeValidator(storable), StringConstraints(min_length=1)]
    reason: Why


class PageSaid(_Said):
    # The numbers of the notes it is made of
    of: Annotated[list[_Number], Field(min_length=1, max_length=MOST_THINGS)]
    page: Folder
    name: Annotated[str, BeforeValidator(storable), StringConstraints(strip_whitespace=True, min_length=1)]
    # Null: the notes as they are, one after the other
    text: Annotated[str, BeforeValidator(storable)] | None = None
    summary: Annotated[str, BeforeValidator(storable), StringConstraints(max_length=300)] = ""
    links: Annotated[list[str], Field(max_length=20)] = []
    left_out: Annotated[list[CutSaid], Field(max_length=50)] = []
    why: Why


class CoreSaid(_Said):
    of: _Number
    line: Annotated[
        str, BeforeValidator(storable), StringConstraints(strip_whitespace=True, min_length=1, max_length=300)
    ]
    why: Why


class NotesSaid(_Said):
    pages: Annotated[list[PageSaid], Field(max_length=MOST_THINGS)]
    left_out: Annotated[list[LeftOutSaid], Field(max_length=MOST_THINGS)] = []
    core: Annotated[list[CoreSaid], Field(max_length=20)] = []


@dataclass(frozen=True)
class Note:
    piece_id: UUID
    # What it is named when the reader doesn't say, and all of its words
    name: str
    text: str
    # Whose claim it stays, whatever the user answers. Such a note has a page of its own
    claimed_by: str | None = None
    # Too long to be shown whole: it comes over as it is
    long: bool = False


def _key(line: str) -> str:
    """A line as a model sees it: what marks and special signs were made is no change of its words."""
    return neutral(line).rstrip()


def _is_blank(line: str) -> bool:
    return not line.strip()


def pages_problem(said: NotesSaid, notes: Mapping[int, Note], room: int) -> str | None:
    """What doesn't hold but for the words, which `reworded` checks. `room`: what the core facts have left."""
    numbers = [number for each in said.pages for number in each.of] + [each.of for each in said.left_out]
    if wrong := unsaid(notes.keys(), numbers):
        return wrong
    if twice := sorted({each for each in numbers if numbers.count(each) > 1}):
        return f"Each note goes on one page, or is left out: {', '.join(map(str, twice[:_TOLD]))}"
    if apart := [n for each in said.pages if len(each.of) > 1 for n in each.of if notes[n].claimed_by]:
        return f"These are someone else's, so each has a page of its own: {', '.join(map(str, apart[:_TOLD]))}"
    return _names_problem(said.pages) or _core_problem(said.core, notes.keys(), max(room, 0))


def _names_problem(pages: Sequence[PageSaid]) -> str | None:
    if bad := [each.name for each in pages if plain_name(each.name) != each.name or names_core_facts(each.name)]:
        return f"These can't be names of pages: {'; '.join(bad[:_TOLD])}"
    named = [(each.page, same_name(each.name)) for each in pages]
    if same := sorted({each.name for each in pages if named.count((each.page, same_name(each.name))) > 1}):
        return f"Two pages have the same name. Make them one, or name them apart: {'; '.join(same[:_TOLD])}"
    return None


def _core_problem(core: Sequence[CoreSaid], numbers: Collection[int], room: int) -> str | None:
    if wrong := {each.of for each in core} - set(numbers):
        return f"There is no text {', '.join(map(str, sorted(wrong)[:_TOLD]))}"
    if (length := sum(len(each.line) + 30 for each in core)) > room:
        return f"The core facts have room for {room} more characters, and these take {length}: keep fewer"
    return None


def reworded(said: PageSaid, notes: Mapping[int, Note]) -> str | None:
    """What isn't the notes' own in the page's text, or what isn't in it, for the model."""
    found = _put_together(said, [notes[each] for each in said.of])
    return found if isinstance(found, str) else None


@dataclass(frozen=True)
class _Together:
    text: str
    left_out: tuple[LeftLines, ...]


def _put_together(said: PageSaid, notes: Sequence[Note]) -> _Together | str:
    """The page from the notes' very lines, or what is wrong with it."""
    lines = {_key(line): line.rstrip("\r\n") for each in notes for line in Page.of(each.text).lines}
    cut = list[LeftLines]()
    for each in said.left_out:
        out = [line for line in each.lines.split("\n") if not _is_blank(line)]
        if unknown := [line for line in out if _key(line) not in lines]:
            return _told("These lines you left out are in none of the notes", unknown)
        if out:
            cut.append(LeftLines(lines="\n".join(lines[_key(line)] for line in out), why=each.reason))
    gone = {line.rstrip() for each in cut for line in each.lines.split("\n")}
    if said.text is None or any(each.long for each in notes):
        page = Page.of(joined(notes))
        left = (line for at, line in enumerate(page.lines) if at < page.body or line.rstrip() not in gone)
        return _Together("".join(left), tuple(cut))
    end = line_break(Page.of(notes[0].text).lines[0])
    text = "".join(f"{lines.get(_key(line), line.rstrip())}{end}" for line in said.text.strip("\n").split("\n"))
    page = Page.of(text)
    new = [at for at, line in enumerate(page.lines) if not _is_blank(line) and _key(line) not in lines]
    if made := [page.lines[at] for at in new if at not in page.own_headings]:
        return _told("These lines are in none of the notes: copy each as it is, and add none", made)
    if wrong := _lost(page, notes, gone):
        return wrong
    return _Together(text, tuple(cut))


def _lost(page: Page, notes: Sequence[Note], cut: Collection[str]) -> str | None:
    there = [line.rstrip() for line in page.lines]
    facts = {line for entry in page.entries(FACTS) for line in entry.as_written}
    if _front(Page.of(notes[0].text)) not in {(), _front(page)}:
        return "Start with what the first note has between its two lines `---`, as it is"
    for each in notes:
        note = Page.of(each.text)
        own = [line.rstrip() for line in note.lines if not _is_blank(line)]
        if missing := [line for line in own if line not in there and line not in cut]:
            return _told("These lines are missing: put them back as they are, or leave them out with a reason", missing)
        # Facts may have moved to their list, and its heading: all the rest stays in the order it was written in
        free = {*cut, *facts, *(note.lines[at].rstrip() for at in note.own_headings)}
        left = iter(there)
        if moved := next((line for line in own if line not in free and line not in left), None):
            return _told("Keep the lines of a note in their order. This one moved", [moved])
    return None


def _front(page: Page) -> tuple[str, ...]:
    return tuple(line.rstrip() for line in page.lines[: page.body] if not _is_blank(line))


def _told(what: str, lines: Sequence[str]) -> str:
    return "\n".join([f"{what}:", *(f"- {line.strip()[:_LINE]}" for line in lines[:_TOLD])])


def joined(notes: Sequence[Note]) -> str:
    """The notes as they are, one after the other. What two of them share is there once."""
    first, *others = (Page.of(each.text) for each in notes)
    for each in others:
        first = with_note(first, each)
    return first.text


def as_it_is(note: Note, why: str) -> NewThing:
    becomes = NoteBecomes(page=PageKind.NOTE, name=note.name, text=note.text, claimed_by=note.claimed_by)
    return NewThing(piece_ids=(note.piece_id,), becomes=becomes, why=why, outcome=Outcome.PROPOSED)


def notes_as_things(said: NotesSaid, notes: Mapping[int, Note]) -> list[NewThing]:
    """The pages first: what a note became says more of it than what the core facts took of it."""
    things = [_page(each, [notes[number] for number in each.of]) for each in said.pages]
    things += [left_out([notes[each.of].piece_id], each.reason) for each in said.left_out]
    # Skipped until its own yes (features §4b)
    things += [
        NewThing(
            piece_ids=(notes[each.of].piece_id,),
            becomes=CoreBecomes(line=each.line),
            why=each.why,
            outcome=Outcome.SKIPPED,
        )
        for each in said.core
    ]
    return things


def _page(said: PageSaid, notes: Sequence[Note]) -> NewThing:
    found = _put_together(said, notes)
    if isinstance(found, str):
        # Asked again once already: nothing of it is changed then
        found = _Together(joined(notes), ())
    becomes = NoteBecomes(
        page=said.page,
        name=said.name,
        text=found.text,
        summary=said.summary,
        links=tuple(said.links),
        left_out=found.left_out,
        claimed_by=notes[0].claimed_by if len(notes) == 1 else None,
    )
    piece_ids = tuple(each.piece_id for each in notes)
    return NewThing(piece_ids=piece_ids, becomes=becomes, why=said.why, outcome=Outcome.PROPOSED)


def says_something(text: str) -> bool:
    page = Page.of(text)
    return any(_WORDS.search(line) for line in page.lines[page.body :]) or page.body > 0
