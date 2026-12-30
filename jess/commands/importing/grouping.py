"""
How a dump is grouped (tech §4.8): the typed answer of the run that looks at it, checked, and cut in parts.

Every piece is in one part, or left out with a reason: an answer that leaves one unsaid doesn't hold.
"""

from collections.abc import Callable, Sequence
from itertools import batched
from typing import Annotated, Any, Self
from uuid import UUID

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from jess.commands.importing.becoming import MOST_THINGS, Heading, PartKind, Why
from jess.commands.importing.columns import Columns
from jess.commands.importing.tree import Tree, ids
from jess.commands.mail_sorting.reading import storable
from jess.db.import_models import ImportPiece

# The most one run is given
PART_BYTES, _PART_FILES = 60_000, 40
_TOLD = 20
_Ref = Annotated[str, StringConstraints(max_length=12)]
_Refs = Annotated[list[_Ref], Field(min_length=1, max_length=500)]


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
    table: _Ref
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
    if unknown := sorted({*refs, *(each.table for each in said.tables)} - tree.nodes.keys()):
        return f"These names aren't in the list: {', '.join(unknown[:_TOLD])}"
    if twice := sorted({each for each in refs if refs.count(each) > 1}):
        return f"Each goes in one place only: {', '.join(twice[:_TOLD])}"
    if missing := tree.missing(refs):
        lines = "\n".join(each.line() for each in missing[:_TOLD])
        return f"Put each of these in a part, or leave it out with a reason:\n{lines}"
    explained = {each.table: each.columns for each in said.tables}
    of_kind = tree.chosen(*(each.of for each in said.parts), *(each.of for each in said.left_out))
    in_tasks = {
        each.id
        for part, pieces in zip(said.parts, of_kind, strict=False)
        if part.kind is PartKind.TASKS
        for each in pieces
    }
    for table in tree.tables:
        if table.ref not in explained:
            if table.pieces[0].id in in_tasks:
                return f"Say what the columns of {table.ref} mean"
        elif wrong := sorted(explained[table.ref].named() - columns.get(table.ref, set())):
            return f"{table.ref} has no column {', '.join(wrong[:_TOLD])}"
    return None


class NewPart(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    kind: PartKind
    title: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    columns: Columns | None = None
    piece_ids: Annotated[tuple[UUID, ...], Field(min_length=1)]

    def named(self, number: int, of: int) -> Self:
        return self if of == 1 else self.model_copy(update={"title": f"{self.title} ({number} of {of})"})


def parts_of(tree: Tree, said: Grouped, size_of: Callable[[ImportPiece], int]) -> list[NewPart]:
    """In the order they are gone through, each small enough for one run and one card."""
    # Those left out too: a name nearer to a piece wins, whichever says it
    groups = tree.chosen(*(each.of for each in said.parts), *(each.of for each in said.left_out))
    explained = {_table(tree.nodes[each.table].pieces[0]): each.columns for each in said.tables}
    order = list(PartKind)
    found: list[NewPart] = []
    for part, pieces in sorted(zip(said.parts, groups, strict=False), key=lambda each: order.index(each[0].kind)):
        cut: list[NewPart] = []
        for some, columns in _cut(pieces, size_of, explained if part.kind is PartKind.TASKS else {}):
            cut.append(NewPart(kind=part.kind, title=part.title, columns=columns, piece_ids=ids(some)))
        found += [each.named(number, len(cut)) for number, each in enumerate(cut, start=1)]
    return found


def left_out_of(tree: Tree, said: Grouped) -> list[tuple[str, tuple[UUID, ...]]]:
    groups = tree.chosen(*(each.of for each in said.parts), *(each.of for each in said.left_out))
    reasons = zip(said.left_out, groups[len(said.parts) :], strict=True)
    return [(each.reason, ids(pieces)) for each, pieces in reasons if pieces]


def _table(piece: ImportPiece) -> tuple[int, str | None] | None:
    return None if piece.row_number is None else (piece.file, piece.table_name)


def _cut(
    pieces: Sequence[ImportPiece],
    size_of: Callable[[ImportPiece], int],
    explained: dict[Any, Columns],
) -> list[tuple[list[ImportPiece], Columns | None]]:
    """A table of tasks by its rows; the rest by how much a run may read."""
    rows: dict[Any, list[ImportPiece]] = {}
    others: list[ImportPiece] = []
    for each in pieces:
        if (table := _table(each)) in explained:
            rows.setdefault(table, []).append(each)
        else:
            others.append(each)
    found: list[tuple[list[ImportPiece], Columns | None]] = [
        (list(some), explained[table])
        for table, all_rows in rows.items()
        for some in batched(all_rows, MOST_THINGS, strict=False)
    ]
    now, size = list[ImportPiece](), 0
    for each in others:
        if now and (size + size_of(each) > PART_BYTES or len(now) == _PART_FILES):
            found.append((now, None))
            now, size = [], 0
        now.append(each)
        size += size_of(each)
    return [*found, *([(now, None)] if now else [])]
