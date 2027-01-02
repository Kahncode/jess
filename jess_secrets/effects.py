"""
What you allowed (tech §1.5), as `jess` passes it on: a grant for each yes to a card, and your trust rules.

An effect leaves only by one of them. A grant is for one exact action, target and version, and is used up by the first
request that names it, whatever becomes of that request. Kept in the vault's file, so a restart brings none back: a used
one stays there until long after it expired.
"""

import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

from jess_secrets.errors import EffectNotAllowedError
from jess_secrets.store import transaction
from shared.core.logging import get_logger
from shared.effect_contract import Claim, Grant, TrustRule, TrustRules, goes_unseen
from shared.forward_contract import ForwardRequest, RunLease
from shared.mcp_contract import McpRequest, McpUse

_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS grants (
        id TEXT PRIMARY KEY, content TEXT NOT NULL, expires_at TEXT NOT NULL, used_at TEXT
    )""",
    # Of a grant for several uses of a tool: those that went out
    "CREATE TABLE IF NOT EXISTS grant_uses (grant_id TEXT NOT NULL, use INTEGER NOT NULL, PRIMARY KEY (grant_id, use))",
    "CREATE TABLE IF NOT EXISTS trust_rules (user_id TEXT PRIMARY KEY, content TEXT NOT NULL)",
)
_KEPT = timedelta(days=1)
# Of what goes through no account (`jess.commands.effects.actions.OWN`)
_OWN = "jess"


@dataclass(frozen=True)
class Opening:
    """A way out opened for an effect of no account: a browser's."""

    user: UUID
    run: RunLease
    connection: str = _OWN


type _Asks = ForwardRequest | McpRequest | McpUse | Opening


class AllowedEffects:
    def __init__(self, vault: Path) -> None:
        self._path = vault

    def keep_grant(self, grant: Grant) -> None:
        with transaction(self._path) as db:
            now = datetime.now(UTC)
            _ready(db).execute("DELETE FROM grants WHERE expires_at < ?", (_text(now - _KEPT),))
            db.execute("DELETE FROM grant_uses WHERE grant_id NOT IN (SELECT id FROM grants)")
            db.execute(
                "INSERT OR IGNORE INTO grants VALUES (?, ?, ?, NULL)",
                (str(grant.id), grant.model_dump_json(), _text(grant.expires_at)),
            )

    def keep_rules(self, rules: TrustRules) -> None:
        with transaction(self._path) as db:
            _ready(db).execute(
                "INSERT INTO trust_rules VALUES (?, ?) ON CONFLICT (user_id) DO UPDATE SET content = excluded.content",
                (str(rules.user), rules.model_dump_json()),
            )

    def take(self, request: _Asks, effect: Claim) -> None:
        """Raise `EffectNotAllowedError` unless something allows it. A grant it names is then used up."""
        with transaction(self._path) as db:
            _ready(db)
            allowed = _use(db, request, effect) if effect.grant else _unseen(db, request, effect)
        if not allowed:
            get_logger().warning("Refused an effect", connection=request.connection, action=effect.action)
            raise EffectNotAllowedError


def _use(db: sqlite3.Connection, request: _Asks, effect: Claim) -> bool:
    query = "SELECT content FROM grants WHERE id = ? AND used_at IS NULL"
    if (found := db.execute(query, (str(effect.grant),)).fetchone()) is None:
        return False
    grant, now = Grant.model_validate_json(found[0]), datetime.now(UTC)
    asked = (request.user, request.connection, effect.action, effect.digest, effect.target, effect.version)
    given = (grant.user, grant.connection, grant.action, grant.digest, grant.target, grant.version)
    asked = (*asked, effect.event, effect.mail, effect.send, effect.reply, effect.file)
    given = (*given, grant.event, grant.mail, grant.send, grant.reply, grant.file)
    if asked != given or grant.expires_at <= now:
        return False
    if grant.uses:
        return _use_one(db, grant, effect)
    if effect.tool != grant.tool:
        return False
    db.execute("UPDATE grants SET used_at = ? WHERE id = ?", (_text(now), str(effect.grant)))
    return True


def _use_one(db: sqlite3.Connection, grant: Grant, effect: Claim) -> bool:
    """One of the uses it is for, unless that one went out. The others still may."""
    if effect.tool not in grant.uses:
        return False
    row = (str(grant.id), grant.uses.index(effect.tool))
    return db.execute("INSERT OR IGNORE INTO grant_uses VALUES (?, ?)", row).rowcount == 1


def _unseen(db: sqlite3.Connection, request: _Asks, effect: Claim) -> bool:
    if effect.answers_you and request.run is None:
        return False
    return goes_unseen(_rules(db, request.user), request.connection, effect)


def _rules(db: sqlite3.Connection, user: UUID) -> list[TrustRule]:
    found = db.execute("SELECT content FROM trust_rules WHERE user_id = ?", (str(user),)).fetchone()
    return TrustRules.model_validate_json(found[0]).rules if found else []


def _ready(db: sqlite3.Connection) -> sqlite3.Connection:
    for statement in _SCHEMA:
        db.execute(statement)
    return db


def _text(at: datetime) -> str:
    return at.astimezone(UTC).isoformat()
