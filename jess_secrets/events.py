"""
What happened to each secret, kept in the vault until `jess` recorded it (tech §6.1, Audit).

An event is written in the transaction of the change it tells, or before the use it tells, so none is ever lost: `jess`
reads them in order, records each once in the inventory and in Activity, then says up to which one it has them.
"""

import sqlite3
from datetime import datetime
from uuid import UUID, uuid7

from pydantic import TypeAdapter

from shared.secrets_contract import EVENTS_PAGE, Happened, SecretEvent

SCHEMA = """CREATE TABLE IF NOT EXISTS events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    secret_id TEXT NOT NULL,
    at TEXT NOT NULL,
    happened TEXT NOT NULL
)"""
_HAPPENED: TypeAdapter[Happened] = TypeAdapter(Happened)


def write_event(db: sqlite3.Connection, *, user: UUID, secret_id: UUID, at: str, happened: Happened) -> None:
    db.execute(
        "INSERT INTO events (id, user_id, secret_id, at, happened) VALUES (?, ?, ?, ?, ?)",
        (str(uuid7()), str(user), str(secret_id), at, happened.model_dump_json()),
    )


def read_events(db: sqlite3.Connection, after: int) -> list[SecretEvent]:
    """The events after that one, the oldest first, a page at most."""
    rows = db.execute(
        "SELECT seq, id, user_id, secret_id, at, happened FROM events WHERE seq > ? ORDER BY seq LIMIT ?",
        (after, EVENTS_PAGE),
    )
    return [
        SecretEvent(
            seq=seq,
            id=UUID(event_id),
            user=UUID(user),
            secret_id=UUID(secret_id),
            at=datetime.fromisoformat(at),
            happened=_HAPPENED.validate_json(happened),
        )
        for seq, event_id, user, secret_id, at, happened in rows
    ]


def forget_events(db: sqlite3.Connection, up_to: int) -> None:
    db.execute("DELETE FROM events WHERE seq <= ?", (up_to,))
