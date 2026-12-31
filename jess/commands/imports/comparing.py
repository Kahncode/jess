"""
Importing again (tech §4.8): each piece of a new dump beside the same thing in the earlier dumps of its source.

A row is the same thing by its id, a file by its id in the app it was read from or by its path, and either by its hash when it moved. A row with no id is the same
by its hash, and what is then left on both sides at one place is one that changed.
"""

import uuid
from collections import Counter, defaultdict
from collections.abc import Callable, Hashable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.imports.views import Comparison, Decision
from jess.db.import_models import ImportPiece, ImportRow
from jess.db.user import require_user
from jess.parsing.model import Thing

type _Table = tuple[str, str | None]


@dataclass(frozen=True)
class NewPiece:
    file: int
    path: str
    media_type: str
    readable: bool
    thing: Thing
    # Of a page read from an app: its id there
    page_id: str | None = None

    @property
    def external_id(self) -> str | None:
        return self.thing.external_id if self.thing.row else self.page_id


@dataclass(frozen=True)
class Earlier:
    """A thing as the last dump that held it had it, with what was decided."""

    id: UUID
    path: str
    table_name: str | None
    row_number: int | None
    external_id: str | None
    sha256: str
    decided: dict[str, Any]


async def one_at_a_time(session: AsyncSession, *sources: str) -> None:
    """Until the transaction ends: a dump is compared, or an answer given, one after the other for a source."""
    user_id = await require_user(session)
    for source in sorted({each.casefold() for each in sources}):
        lock = {"lock": f"import:{user_id}:{source}"}
        await session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:lock, 0))"), lock)


async def compare(session: AsyncSession, source: str, pieces: Sequence[NewPiece]) -> list[dict[str, Any]]:
    """The row of each piece, in the same order."""
    earlier = match(pieces, await _earlier(session, source))
    return [_row(new, earlier.get(at)) for at, new in enumerate(pieces)]


async def _earlier(session: AsyncSession, source: str) -> list[Earlier]:
    """Of every dump of this source, a thing as it was last."""
    piece, later = ImportPiece, aliased(ImportPiece)
    query = (
        select(piece)
        .join(ImportRow, ImportRow.id == piece.import_id)
        .where(func.lower(ImportRow.source) == func.lower(source), piece.left_out.is_(False))
        .where(~select(later.id).where(later.earlier_id == piece.id).exists())
        .order_by(piece.id)
    )
    decided = ("decision", "decided_at", "reason", "became_kind", "became_ref", "became_version")
    return [
        Earlier(
            each.id,
            each.path,
            each.table_name,
            each.row_number,
            each.external_id,
            each.sha256 or "",
            {name: getattr(each, name) for name in decided},
        )
        for each in (await session.execute(query)).scalars()
    ]


def _row(new: NewPiece, earlier: Earlier | None) -> dict[str, Any]:
    thing = new.thing
    row: dict[str, Any] = {
        "id": uuid.uuid7(),
        "file": new.file,
        "path": new.path,
        "table_name": thing.table,
        "row_number": thing.row,
        "external_id": new.external_id,
        "media_type": new.media_type,
        "readable": new.readable,
        "sha256": None if thing.only_secrets else thing.sha256,
        "secrets": [each.model_dump() for each in thing.secrets],
        "left_out": thing.only_secrets,
        "compared": None if thing.only_secrets else Comparison.NEW,
        "earlier_id": None,
        "decision": None,
        "decided_at": None,
        "reason": None,
        "became_kind": None,
        "became_ref": None,
        "became_version": None,
    }
    if earlier is None:
        return row
    row |= {**earlier.decided, "earlier_id": earlier.id}
    if earlier.sha256 != thing.sha256:
        # What it became stays known, and it is asked about again
        return row | {"compared": Comparison.CHANGED, "decision": None, "decided_at": None, "reason": None}
    refused = earlier.decided["decision"] == Decision.REFUSED
    return row | {"compared": Comparison.REFUSED if refused else Comparison.SAME}


def match(pieces: Sequence[NewPiece], earlier: Sequence[Earlier]) -> dict[int, Earlier]:
    """The earlier one of each piece that has one, by its place in `pieces`. Each is matched once."""
    new = {at: each for at, each in enumerate(pieces) if not each.thing.only_secrets}
    old = {each.id: each for each in earlier}
    found: dict[int, Earlier] = {}

    def by(new_key: Callable[[NewPiece], Hashable], old_key: Callable[[Earlier], Hashable]) -> None:
        """Match those with the same key, in their order. None: it has none."""
        there: dict[Hashable, list[UUID]] = defaultdict(list)
        for each in reversed(old.values()):
            if (key := old_key(each)) is not None:
                there[key].append(each.id)
        for at in list(new):
            key = new_key(new[at])
            if key is not None and there.get(key):
                found[at] = old.pop(there[key].pop())
                del new[at]

    moved = _moved_tables(new.values(), old.values())

    def table(each: NewPiece) -> _Table:
        """As it was called in the earlier dump."""
        return moved.get((each.path, each.thing.table), (each.path, each.thing.table))

    by(
        lambda each: (*table(each), each.thing.external_id) if each.thing.external_id else None,
        lambda each: (each.path, each.table_name, each.external_id) if each.external_id else None,
    )
    by(
        lambda each: (*table(each), each.thing.sha256) if each.thing.row else None,
        lambda each: (each.path, each.table_name, each.sha256) if each.row_number else None,
    )
    by(
        lambda each: (*table(each), each.thing.row) if each.thing.row and not each.thing.external_id else None,
        lambda each: (
            (each.path, each.table_name, each.row_number) if each.row_number and not each.external_id else None
        ),
    )
    by(
        lambda each: None if each.thing.row else each.page_id,
        lambda each: None if each.row_number else each.external_id,
    )
    # Two pages with ids of their own aren't the same for being called the same
    by(
        lambda each: None if each.thing.row or each.page_id else each.path,
        lambda each: None if each.row_number else each.path,
    )
    by(
        lambda each: None if each.thing.row else each.path,
        lambda each: None if each.row_number or each.external_id else each.path,
    )
    by(lambda each: (each.thing.row is None, each.thing.sha256), lambda each: (each.row_number is None, each.sha256))
    return found


def _moved_tables(new: Iterable[NewPiece], old: Iterable[Earlier]) -> dict[_Table, _Table]:
    """A table under a name no earlier one had, such as one with the day in it: the one it shares the most rows with."""
    was: dict[str, set[_Table]] = defaultdict(set)
    known: set[_Table] = set()
    for each in old:
        if each.row_number is not None:
            known.add((each.path, each.table_name))
            was[each.sha256].add((each.path, each.table_name))
    shared: dict[_Table, Counter[_Table]] = defaultdict(Counter)
    there: set[_Table] = set()
    for each in new:
        if each.thing.row is not None:
            there.add(this := (each.path, each.thing.table))
            if this not in known:
                shared[this].update(was.get(each.thing.sha256, ()))
    moved: dict[_Table, _Table] = {}
    for this, tables in shared.items():
        for before, _ in tables.most_common():
            if before not in there and before not in moved.values():
                moved[this] = before
                break
    return moved
