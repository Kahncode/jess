"""
Reading the event log (tech §1.16): the events after a cursor, in the order the stream sends them.

Events are read in the order (`tx`, `id`): the id of the transaction that wrote them, then their own. A transaction
may commit after a later one, so an event is read only once every transaction before it has ended (`tx` under the
snapshot's `xmin`): an event read later never sorts before the cursor, and none is skipped.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Self
from uuid import UUID

from sqlalchemy import select, text, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.models import Event
from jess.db.notification_models import AppNotice

# The transactions still running when the statement started are all at or after this one
_SETTLED: str = "pg_snapshot_xmin(pg_current_snapshot())::text::bigint"
_CURSOR = re.compile(r"^(\d{1,19}):([0-9a-f-]{36})$")
# More events than this behind, and the app refetches everything rather than each of them
MAX_REPLAY = 200
# The events of notifications to show in the app, each for one device
NOTICES = AppNotice.__tablename__


@dataclass(frozen=True, order=True)
class Cursor:
    """Where a stream is in the log: the last event it sent, or `START`, before any event."""

    tx: int
    id: UUID

    def __str__(self) -> str:
        return f"{self.tx}:{self.id}"

    @classmethod
    def parse(cls, value: str | None) -> Self | None:
        """The cursor a client sent back as `Last-Event-ID`, or None if it isn't one."""
        match = _CURSOR.match(value or "")
        if match is None:
            return None
        try:
            return cls(int(match[1]), UUID(match[2]))
        except ValueError:
            return None


START = Cursor(0, UUID(int=0))


@dataclass(frozen=True)
class LogEvent:
    cursor: Cursor
    # The tables its change set wrote, `change_sets` included
    tables: list[str]


async def tail(session: AsyncSession) -> Cursor:
    """The last event every stream may already send: a new stream starts after it."""
    query = (
        select(Event.tx, Event.id).where(Event.tx < text(_SETTLED)).order_by(Event.tx.desc(), Event.id.desc()).limit(1)
    )
    row = (await session.execute(query)).first()
    return START if row is None else Cursor(*row)


async def is_kept(session: AsyncSession, cursor: Cursor) -> bool:
    """Whether the log still holds this event: if not, events after it may be gone too."""
    query = select(Event.id).where(Event.tx == cursor.tx, Event.id == cursor.id)
    return (await session.execute(query)).first() is not None


async def read_after(session: AsyncSession, cursor: Cursor) -> list[LogEvent] | None:
    """The events after the cursor, oldest first; None when more than `MAX_REPLAY` are."""
    query = (
        select(Event.tx, Event.id, Event.tables)
        .where(tuple_(Event.tx, Event.id) > tuple_(cursor.tx, cursor.id), Event.tx < text(_SETTLED))
        .order_by(Event.tx, Event.id)
        .limit(MAX_REPLAY + 1)
    )
    rows = (await session.execute(query)).all()
    return None if len(rows) > MAX_REPLAY else [LogEvent(Cursor(tx, id_), list(tables)) for tx, id_, tables in rows]


async def notices_for(
    session: AsyncSession, device: UUID | None, events: Sequence[LogEvent]
) -> dict[int, list[dict[str, Any]]]:
    """The notifications these events tell of that are for this device, by the transaction that wrote them."""
    if not events or device is None:
        return {}
    written = AppNotice.tx.in_({each.cursor.tx for each in events})
    query = select(AppNotice).where(AppNotice.session_id == device, written).order_by(AppNotice.id)
    found: dict[int, list[dict[str, Any]]] = {}
    for row in (await session.execute(query)).scalars():
        less = [str(each) for each in row.less]
        shown = {"id": str(row.id), "title": row.title, "body": row.body, "opens": row.opens, "less": less}
        found.setdefault(row.tx, []).append(shown)
    return found
