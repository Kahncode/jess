"""
The runs `jess` revoked (tech §1.5): nothing more is sent for one, whatever it still asks.

`secrets` can't read the database: a request says which run it is for, with its fence token and when its lease ends, and
`jess` says when a token is void. Kept in the vault's file, so a restart forgets none. A row older than any lease can
last is of no more use, and goes.
"""

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

from jess_secrets.errors import RunRevokedError
from jess_secrets.store import transaction
from shared.secrets_contract import RevokeRun, RunLease

_SCHEMA = "CREATE TABLE IF NOT EXISTS revoked_runs (run TEXT PRIMARY KEY, token INTEGER NOT NULL, at TEXT NOT NULL)"
# Far longer than a lease, which `jess` renews every few seconds and never for a stopped run
_KEPT = timedelta(days=1)


class RevokedRuns:
    def __init__(self, vault: Path) -> None:
        self._path = vault

    def revoke(self, asked: RevokeRun) -> None:
        """Void the run's token, and every older one. A later word on an older token changes nothing."""
        now = datetime.now(UTC)
        with transaction(self._path) as db:
            _ready(db).execute("DELETE FROM revoked_runs WHERE at < ?", ((now - _KEPT).isoformat(),))
            db.execute(
                "INSERT INTO revoked_runs VALUES (?, ?, ?)"
                " ON CONFLICT (run) DO UPDATE SET token = max(token, excluded.token), at = excluded.at",
                (str(asked.run), asked.token, now.isoformat()),
            )

    def check(self, lease: RunLease | None) -> None:
        """Raise `RunRevokedError` when the request's run may ask for nothing more. One outside a run always may."""
        if lease is None:
            return
        if lease.expires_at <= datetime.now(UTC):
            raise RunRevokedError
        with transaction(self._path) as db:
            query = "SELECT token FROM revoked_runs WHERE run = ?"
            found = _ready(db).execute(query, (str(lease.run),)).fetchone()
        if found is not None and lease.token <= found[0]:
            raise RunRevokedError


def _ready(db: sqlite3.Connection) -> sqlite3.Connection:
    db.execute(_SCHEMA)
    return db
