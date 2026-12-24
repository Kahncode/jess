"""
Which calendar is the Jess calendar, as `secrets` found out for itself (tech §5.1): the one place Jess may write freely.

`jess` only names a calendar. It is taken when it carries this instance's marker or, once you said so in the app, when it
is called "Jess" or carries another instance's marker; always one you own, never an account's main one. Its id is then
kept in the vault's file, so it stays known when you rename it, edit its description or remove the account.
"""

import sqlite3
from pathlib import Path
from uuid import UUID

from pydantic import BaseModel, Field

from jess_secrets.store import transaction
from shared.calendar_contract import JESS_CALENDAR_NAME, instance_in

_SCHEMA = "CREATE TABLE IF NOT EXISTS jess_calendars (user_id TEXT PRIMARY KEY, calendar_id TEXT NOT NULL)"


class Entry(BaseModel):
    """A calendar in the account's list, as Google gives it."""

    id: str
    summary: str = ""
    summary_override: str = Field(default="", alias="summaryOverride")
    description: str = ""
    access_role: str = Field(default="", alias="accessRole")
    primary: bool = False

    def is_marked(self, user: UUID) -> bool:
        return self._may_be() and instance_in(self.description) == user

    def may_be_adopted(self) -> bool:
        """After your yes only."""
        named = JESS_CALENDAR_NAME in {self.summary, self.summary_override}
        return self._may_be() and (named or instance_in(self.description) is not None)

    def _may_be(self) -> bool:
        return self.access_role == "owner" and not self.primary


class JessCalendars:
    def __init__(self, vault: Path) -> None:
        self._path = vault

    def held(self, user: UUID) -> str | None:
        with transaction(self._path) as db:
            query = "SELECT calendar_id FROM jess_calendars WHERE user_id = ?"
            found = _ready(db).execute(query, (str(user),)).fetchone()
        return found[0] if found else None

    def keep(self, user: UUID, calendar_id: str) -> None:
        with transaction(self._path) as db:
            _ready(db).execute("INSERT OR REPLACE INTO jess_calendars VALUES (?, ?)", (str(user), calendar_id))


def _ready(db: sqlite3.Connection) -> sqlite3.Connection:
    db.execute(_SCHEMA)
    return db
