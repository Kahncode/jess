"""What the run that groups a dump sees of it: the names in it, its README, and its tables (tech §4.8)."""

import json
from collections.abc import Sequence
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

if TYPE_CHECKING:
    # `jess.ai` and the agents use the commands
    from jess.outside.gate import Gate

_README = 20_000
# Of a table: how many rows are shown, how many are looked at for what its columns hold, and how many values of each
_ROWS_SHOWN, _ROWS_READ, _VALUES = 3, 2_000, 30
_LONGEST_VALUE = 60
_LINES_AT_ONCE = 50
_TABLES = 40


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
    columns: dict[str, set[str]] = {}
    for table in tree.tables[:_TABLES]:
        shown, columns[table.ref] = await _table(row.id, table)
        parts.append(shown)
    known = await clear_words(gate, found_in, parts[1:])
    said = [_say(gate, each, known[each]) for each in parts[1:]]
    return "\n\n".join([parts[0], *said]), columns


def _say(gate: Gate, text: str, verdict: Verdict) -> str:
    if verdict is Verdict.CLEAR:
        return gate.say(text, verdict)
    # Its short names are code's: what is held back can still be put somewhere
    refs = [line.strip().partition(":")[0] for line in text.splitlines()]
    named = [each for each in refs if each[:1] in {"D", "F", "T"} and each[1:].isdigit()]
    return f"{gate.say(text, verdict)}\nIts short names: {', '.join(named)}"


async def _table(import_id: UUID, table: Node) -> tuple[str, set[str]]:
    texts = await texts_of(import_id, table.pieces[:_ROWS_READ])
    rows: list[dict[str, Any]] = [json.loads(text) for text in texts.values() if text]
    names = list(dict.fromkeys(name for row in rows for name in row))
    lines = [f"{table.ref}: a table of {len(table.pieces)} rows. Its columns:"]
    for name in names:
        values = list(dict.fromkeys(_short(row.get(name)) for row in rows if row.get(name) not in (None, "", [])))
        few = len(values) <= _VALUES
        said = f"only {', '.join(values)}" if few else f"such as {', '.join(values[:3])}"
        lines.append(f"- {name}: {said if values else 'empty'}")
    first = [json.dumps(row, ensure_ascii=False)[:1_000] for row in rows[:_ROWS_SHOWN]]
    return "\n".join([*lines, "The first rows:", *first]), set(names)


def _short(value: object) -> str:
    said = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    return json.dumps(" ".join(said.split())[:_LONGEST_VALUE], ensure_ascii=False)
