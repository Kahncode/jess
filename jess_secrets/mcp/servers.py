"""
The servers `jess` connected: where each connection goes, how it signs in, and which of its tools were picked.

Kept in the vault's file, and written only when you connect one or pick its tools. A connection without a row here
sends nothing.
"""

import sqlite3
from pathlib import Path
from uuid import UUID

from jess_secrets.errors import RefusedAddressError, WrongConnectionError
from jess_secrets.store import transaction
from shared.mcp_contract import McpServer, is_mcp

_SCHEMA = "CREATE TABLE IF NOT EXISTS mcp_servers (connection TEXT PRIMARY KEY, content TEXT NOT NULL)"


class McpServers:
    def __init__(self, vault: Path) -> None:
        self._path = vault

    def keep(self, server: McpServer) -> None:
        if not is_mcp(server.connection):
            raise WrongConnectionError
        with transaction(self._path) as db:
            held = _read(db, server.connection)
            if held is not None and _goes(held) != _goes(server):
                raise RefusedAddressError
            db.execute(
                "INSERT INTO mcp_servers VALUES (?, ?) ON CONFLICT (connection) DO UPDATE SET content = excluded.content",
                (server.connection, server.model_dump_json()),
            )

    def of(self, user: UUID, connection: str) -> McpServer:
        """Refused for a connection it doesn't know, or another user's."""
        with transaction(self._path) as db:
            held = _read(db, connection)
        if held is None or held.user != user:
            raise WrongConnectionError
        return held

    def forget(self, user: UUID, connection: str) -> None:
        with transaction(self._path) as db:
            if (held := _read(db, connection)) is not None and held.user == user:
                db.execute("DELETE FROM mcp_servers WHERE connection = ?", (connection,))


def on_the_web(server: McpServer) -> str:
    """Its address. WrongConnectionError: it has none, for it runs in the sandbox or is an API."""
    if server.address is None:
        raise WrongConnectionError
    return server.address


def _goes(server: McpServer) -> tuple[UUID, str | None, frozenset[str] | None]:
    """Whose it is and where it goes, which never changes: a key was given for this."""
    return server.user, server.address, frozenset(server.api.hosts) if server.api else None


def _read(db: sqlite3.Connection, connection: str) -> McpServer | None:
    db.execute(_SCHEMA)
    found = db.execute("SELECT content FROM mcp_servers WHERE connection = ?", (connection,)).fetchone()
    return McpServer.model_validate_json(found[0]) if found else None
