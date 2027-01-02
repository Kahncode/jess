"""
How a dump is grouped (tech §4.8): the typed answer of the run that looks at it, checked, and cut in parts.

Every piece is in one part, or left out with a reason: an answer that leaves one unsaid doesn't hold.
"""

from collections.abc import Callable, Mapping, Sequence
from typing import Annotated, Self
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from jess.commands.importing.becoming import MOST_THINGS, Heading, PartKind, Why
from jess.commands.importing.columns import Columns
from jess.commands.importing.notes_files import is_file
from jess.commands.importing.tree import Tree, ids
from jess.commands.mail_sorting.reading import storable
from jess.db.import_models import ImportPiece

# The most one run is given
PART_BYTES, _PART_FILES = 60_000, 40
# What works together is read together, in one call: a job, its scripts and its skills
WORK_BYTES = 120_000
_TOLD = 20
_Ref = Annotated[str, StringConstraints(max_length=12)]
_Refs = Annotated[list[_Ref], Field(min_length=1, max_length=500)]
# The file it is in, and its name there. None: not a row of one
type Table = tuple[int, str | None] | None


class _Said(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PartSaid(_Said):
    kind: PartKind
    title: Heading
    of: _Refs


class LeftOutSaid(_Said):
    of: _Refs
    reason: Why


class TableSaid(_Said):
    # Tables that mean the same by the same names are said once
    of: _Refs
    columns: Columns


class Grouped(_Said):
    # What is there and how it hangs together, for the runs that read one part
    page: Annotated[str, BeforeValidator(storable), StringConstraints(strip_whitespace=True, max_length=4_000)]
    parts: Annotated[list[PartSaid], Field(max_length=200)]
    left_out: Annotated[list[LeftOutSaid], Field(max_length=200)] = []
    # Of each table in a part of tasks
    tables: Annotated[list[TableSaid], Field(max_length=100)] = []


def problem(tree: Tree, columns: dict[str, set[str]], said: Grouped) -> str | None:
    """What doesn't hold of it, for the model. `columns`: the names of those of each table."""
    refs = [ref for each in (*said.parts, *said.left_out) for ref in each.of]
    named = {*refs, *(ref for each in said.tables for ref in each.of)}
    if unknown := sorted(each for each in named if not tree.knows(each)):
        return f"These names aren't in the list: {', '.join(unknown[:_TOLD])}"
    if twice := sorted({each for each in refs if refs.count(each) > 1}):
        return f"Each goes in one place only: {', '.join(twice[:_TOLD])}"
    if missing := tree.missing(refs):
        lines = "\n".join(each.line() for each in missing[:_TOLD])
        return f"Put each of these in a part, or leave it out with a reason:\n{lines}"
    explained = columns_said(tree, said)
    of_kind = tree.chosen(*(each.of for each in said.parts), *(each.of for each in said.left_out))
    in_tasks = {
        each.id
        for part, pieces in zip(said.parts, of_kind, strict=False)
        if part.kind is PartKind.TASKS
        for each in pieces
    }
    ours = [each for each in tree.tables if each.pieces[0].id in in_tasks]
    # All at once: it is asked again once only
    if unsaid := [each.ref for each in ours if table_of(each.pieces[0]) not in explained]:
        return f"Say what the columns of these mean: {', '.join(unsaid[:_TOLD])}"
    wrong = {each.ref: explained[table_of(each.pieces[0])].named() - columns.get(each.ref, set()) for each in ours}
    lines = [f"{ref} has no column {', '.join(sorted(names)[:_TOLD])}" for ref, names in wrong.items() if names]
    return "\n".join(lines[:_TOLD]) or None


def columns_said(tree: Tree, said: Grouped) -> dict[Table, Columns]:
    """Of each table: by its own name before that of a folder it is in."""
    groups = tree.chosen(*(each.of for each in said.tables))
    return {
        table: each.columns
        for each, pieces in zip(said.tables, groups, strict=True)
        for table in dict.fromkeys(table_of(piece) for piece in pieces)
        if table is not None
    }


class NewPart(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    kind: PartKind
    title: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    columns: Columns | None = None
    piece_ids: Annotated[tuple[UUID, ...], Field(min_length=1)]

    def named(self, number: int, of: int) -> Self:
        return self if of == 1 else self.model_copy(update={"title": f"{self.title} ({number} of {of})"})


def parts_of(
    tree: Tree, said: Grouped, size_of: Callable[[ImportPiece], int], above: Mapping[UUID, UUID]
) -> list[NewPart]:
    """
    In the order they are gone through, each small enough for one run.

    `above`: the row each step is of, and the note that shows each file.
    """
    groups = _groups(tree, said, above)
    explained = columns_said(tree, said)
    order = list(PartKind)
    found: list[NewPart] = []
    for part, pieces in sorted(zip(said.parts, groups, strict=False), key=lambda each: order.index(each[0].kind)):
        cut: list[NewPart] = []
        for some, columns in _cut(pieces, size_of, explained if part.kind is PartKind.TASKS else {}, above, part.kind):
            cut.append(NewPart(kind=part.kind, title=part.title, columns=columns, piece_ids=ids(some)))
        found += [each.named(number, len(cut)) for number, each in enumerate(cut, start=1)]
    return found


def _groups(tree: Tree, said: Grouped, above: Mapping[UUID, UUID]) -> list[list[ImportPiece]]:
    """Of each part, then of each reason to leave out. A file goes with the note that shows it, unless it is of a part of work."""
    # Those left out too: a name nearer to a piece wins, whichever says it
    groups = tree.chosen(*(each.of for each in said.parts), *(each.of for each in said.left_out))
    kinds = [part.kind for part in said.parts]
    in_notes = {
        each.id: number
        for number, (kind, pieces) in enumerate(zip(kinds, groups, strict=False))
        if kind is PartKind.NOTES
        for each in pieces
    }
    found: list[list[ImportPiece]] = [[] for _ in groups]
    for number, pieces in enumerate(groups):
        is_work = number < len(kinds) and kinds[number] is PartKind.WORK
        for each in pieces:
            note = above.get(each.id) if is_file(each) and not is_work else None
            found[in_notes.get(note, number) if note else number].append(each)
    return found


def left_out_of(tree: Tree, said: Grouped, above: Mapping[UUID, UUID]) -> list[tuple[str, tuple[UUID, ...]]]:
    groups = _groups(tree, said, above)
    reasons = zip(said.left_out, groups[len(said.parts) :], strict=True)
    return [(each.reason, ids(pieces)) for each, pieces in reasons if pieces]


def table_of(piece: ImportPiece) -> Table:
    return None if piece.row_number is None else (piece.file, piece.table_name)


def _cut(
    pieces: Sequence[ImportPiece],
    size_of: Callable[[ImportPiece], int],
    explained: Mapping[Table, Columns],
    above: Mapping[UUID, UUID],
    kind: PartKind,
) -> list[tuple[list[ImportPiece], Columns | None]]:
    """A table of tasks by its rows; the rest by how much a run may read."""
    rows: dict[Table, list[ImportPiece]] = {}
    others: list[ImportPiece] = []
    for each in pieces:
        if (table := table_of(each)) in explained:
            rows.setdefault(table, []).append(each)
        else:
            others.append(each)
    found: list[tuple[list[ImportPiece], Columns | None]] = [
        (some, explained[table]) for table, all_rows in rows.items() for some in _batches(all_rows, above)
    ]
    # A script is read, and isn't a file beside notes
    most = WORK_BYTES if kind is PartKind.WORK else PART_BYTES
    kept_whole = set[UUID]() if kind is PartKind.WORK else {each.id for each in others if is_file(each)}
    ids_there, shown = {each.id for each in others}, dict[UUID, list[ImportPiece]]()
    for each in others:
        if each.id in kept_whole and (note := above.get(each.id)) in ids_there and note is not None:
            shown.setdefault(note, []).append(each)
    beside = {each.id for some in shown.values() for each in some}
    now, size, files = list[ImportPiece](), 0, 0
    for each in others:
        if each.id in beside:
            continue
        # No model reads a file kept as it is
        own = 0 if each.id in kept_whole else size_of(each)
        if now and (size + own > most or files == _PART_FILES):
            found.append((now, None))
            now, size, files = [], 0, 0
        # A file that a note shows is on the card of the note
        now += [each, *shown.get(each.id, ())]
        size, files = size + own, files + 1
    return [*found, *([(now, None)] if now else [])]


def _batches(rows: Sequence[ImportPiece], above: Mapping[UUID, UUID]) -> list[list[ImportPiece]]:
    """As many as one card holds, but a task is never cut from its steps, however many it has."""
    families: dict[UUID, list[ImportPiece]] = {}
    for each in rows:
        families.setdefault(above.get(each.id, each.id), []).append(each)
    found: list[list[ImportPiece]] = [[]]
    for family in families.values():
        if found[-1] and len(found[-1]) + len(family) > MOST_THINGS:
            found.append([])
        found[-1] += family
    return found
