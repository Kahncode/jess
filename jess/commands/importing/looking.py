"""What the run that groups a dump sees of it: the names in it, its README, and its tables (tech §4.8)."""

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from itertools import batched
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.beside import FoundIn
from jess.commands.importing.tree import Node, Tree
from jess.commands.imports.content import texts_of
from jess.commands.injection.checked import Verdict, verdicts
from jess.db.import_models import ImportPiece, ImportRow
from jess.parsing.archives import Sifting

if TYPE_CHECKING:
    # `jess.ai` and the agents use the commands
    from jess.outside.gate import Gate

_README = 20_000
# Of a table: how many rows are shown, how many are looked at for what its columns hold, and how many values of each
_ROWS_SHOWN, _ROWS_READ, _VALUES = 3, 2_000, 30
_LONGEST_VALUE = 60
# Of each row, when all are shown
_ROW = 400
_LINES_AT_ONCE = 50
# How many sorts of tables, by their columns, are shown with what they hold: of the others, the columns alone
_TABLES = 40


@dataclass
class _Sort:
    """The tables with the same columns."""

    tables: list[Node] = field(default_factory=list)
    rows: list[dict[str, Any]] = field(default_factory=list)


async def to_group(session: AsyncSession, import_id: UUID) -> list[ImportPiece]:
    """The pieces nothing was decided of yet: what is the same as in an earlier dump keeps what you said of it."""
    query = select(ImportPiece).where(
        ImportPiece.import_id == import_id, ImportPiece.left_out.is_(False), ImportPiece.decision.is_(None)
    )
    return list((await session.execute(query.order_by(ImportPiece.id))).scalars())


async def clear_words(gate: Gate, found_in: FoundIn, texts: Sequence[str]) -> dict[str, Verdict]:
    """The verdict on each of these, checked together. Raises what stopped the check when one couldn't be."""
    if not texts:
        return {}
    from jess.outside.reader import UncheckedError  # noqa: PLC0415 - as above

    if (await gate.verdicts({found_in: list(texts)}))[found_in] is Verdict.UNCHECKED:
        raise gate.stopped or UncheckedError
    async with gate.held.record.transaction() as session:
        return await verdicts(session, set(texts))


async def told(gate: Gate, row: ImportRow, tree: Tree) -> tuple[str, dict[str, set[str]]]:
    """All of it as text, someone else's words checked and marked, and the names of each table's columns."""
    found_in = FoundIn(place="import", id=row.id, name=row.source)
    lines = ["\n".join(some) for some in batched(tree.lines(), _LINES_AT_ONCE, strict=False)]
    parts = [f'What they brought from "{row.source}". Each line starts with its short name.', *lines]
    readme = tree.readme()
    if readme is not None and (text := (await texts_of(row.id, readme.pieces))[readme.pieces[0].id]):
        parts.append(f"{readme.ref} says:\n{text[:_README]}")
    columns, shown = await _tables(row.id, tree.tables)
    parts += shown
    known = await clear_words(gate, found_in, parts[1:])
    said = [_say(gate, each, known[each]) for each in parts[1:]]
    return "\n\n".join([parts[0], *said]), columns


def _say(gate: Gate, text: str, verdict: Verdict) -> str:
    if verdict is Verdict.CLEAR:
        return gate.say(text, verdict)
    # Its short names are code's: what is held back can still be put somewhere
    refs = [ref for line in text.splitlines() for ref in line.strip().partition(":")[0].split(", ")]
    named = [each for each in refs if each[:1] in {"D", "F", "T"} and each[1:].isdigit()]
    return f"{gate.say(text, verdict)}\nIts short names: {', '.join(named)}"


async def _tables(import_id: UUID, tables: Sequence[Node]) -> tuple[dict[str, set[str]], list[str]]:
    """The names of the columns of each, all of them, and what is said of them: once for those with the same ones."""
    columns: dict[str, set[str]] = {}
    sorts: dict[tuple[str, ...], _Sort] = {}
    async with Sifting() as sifting:
        for table in tables:
            texts = await texts_of(import_id, table.pieces[:_ROWS_READ], sifting)
            rows: list[dict[str, Any]] = [json.loads(text) for text in texts.values() if text]
            columns[table.ref] = {name for row in rows for name in row}
            sort = sorts.setdefault(tuple(sorted(columns[table.ref])), _Sort())
            sort.tables.append(table)
            sort.rows += rows[: _ROWS_READ - len(sort.rows)]
    found = list(sorts.values())
    # Of many tables, also apart from what they hold: words in one that seem to give orders hide that of all of them
    brief = [_columns_alone(each) for at, each in enumerate(found) if at >= _TABLES or len(each.tables) > 1]
    return columns, [
        *(_with_values(each) for each in found[:_TABLES]),
        *("\n".join(some) for some in batched(brief, _LINES_AT_ONCE, strict=False)),
    ]


def _named(sort: _Sort) -> str:
    refs, count = ", ".join(each.ref for each in sort.tables), sum(len(each.pieces) for each in sort.tables)
    if len(sort.tables) == 1:
        return f"{refs}: a table of {count} rows."
    return f"{refs}: {len(sort.tables)} tables with the same columns, {count} rows in all."


def _columns_alone(sort: _Sort) -> str:
    names = dict.fromkeys(name for row in sort.rows for name in row)
    return f"{_named(sort)} Its columns: {', '.join(names)}"


def _with_values(sort: _Sort) -> str:
    rows, lines = sort.rows, [f"{_named(sort)} Its columns:"]
    for name in dict.fromkeys(name for row in rows for name in row):
        values = list(dict.fromkeys(_short(row.get(name)) for row in rows if row.get(name) not in (None, "", [])))
        few = len(values) <= _VALUES
        said = f"only {', '.join(values)}" if few else f"such as {', '.join(values[:3])}"
        lines.append(f"- {name}: {said if values else 'empty'}")
    names = list(sort.tables[0].row_refs()) if len(sort.tables) == 1 else []
    if names and len(names) == len(rows):
        # Each may belong with something else, as a job with its scripts
        each_row = [
            f"{ref}: {json.dumps(row, ensure_ascii=False)[:_ROW]}" for ref, row in zip(names, rows, strict=True)
        ]
        return "\n".join([*lines, "Its rows, each with its short name:", *each_row])
    first = [json.dumps(row, ensure_ascii=False)[:1_000] for row in rows[:_ROWS_SHOWN]]
    return "\n".join([*lines, "The first rows:", *first])


def _short(value: object) -> str:
    said = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return json.dumps(" ".join(said.split())[:_LONGEST_VALUE], ensure_ascii=False)
