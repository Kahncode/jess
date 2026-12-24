"""
The passkeys that may confirm going back to a time (tech §2.8, D76), kept in the vault's file.

`jess` reports each passkey it creates, and could report one of its own. So a passkey is only taken once the server asked
for it: `jess setup-code`, run as root, opens a window of 15 minutes for one passkey (`expect`), the time its code works.
What is kept is the public half: nothing secret, but nothing `jess` can write either.
"""

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

from webauthn import verify_authentication_response
from webauthn.helpers import base64url_to_bytes
from webauthn.helpers.exceptions import WebAuthnException

from jess_secrets.errors import VaultError
from jess_secrets.settings import RelyingParty
from jess_secrets.store import transaction
from shared.approval_contract import NewPasskey

# As long as a setup code works (jess/access/setup_codes.py)
WINDOW = timedelta(minutes=15)
_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS passkeys (
        credential_id BLOB PRIMARY KEY,
        user_id TEXT NOT NULL,
        public_key BLOB NOT NULL,
        sign_count INTEGER NOT NULL
    )""",
    "CREATE TABLE IF NOT EXISTS expected_passkey (only INTEGER PRIMARY KEY CHECK (only = 1), until TEXT NOT NULL)",
)
# What a broken or forged answer raises while it is parsed or checked
_REFUSED = (WebAuthnException, ValueError, TypeError, KeyError)


class PasskeyRefusedError(VaultError):
    """Not a fresh answer from a passkey that may confirm: nothing is approved."""


def _ready(db: sqlite3.Connection) -> sqlite3.Connection:
    for statement in _SCHEMA:
        db.execute(statement)
    return db


def expect(path: Path, now: datetime) -> None:
    """The next passkey created may confirm, for 15 minutes. For the host alone: no route calls it."""
    with transaction(path) as db:
        until = (now + WINDOW).astimezone(UTC).isoformat()
        _ready(db).execute("INSERT OR REPLACE INTO expected_passkey VALUES (1, ?)", (until,))


def trust(path: Path, new: NewPasskey, now: datetime) -> bool:
    """Keep the passkey, if the server expects one: it is the only one that window takes."""
    with transaction(path) as db:
        found = _ready(db).execute("DELETE FROM expected_passkey RETURNING until").fetchone()
        if found is None or datetime.fromisoformat(found[0]) <= now:
            return False
        db.execute(
            "INSERT OR REPLACE INTO passkeys VALUES (?, ?, ?, 0)", (new.credential_id, str(new.user), new.public_key)
        )
        return True


def trusted(path: Path, user: UUID, among: list[bytes]) -> list[bytes]:
    """Those of `among` that may confirm."""
    with transaction(path) as db:
        rows = _ready(db).execute("SELECT credential_id FROM passkeys WHERE user_id = ?", (str(user),)).fetchall()
    return [credential_id for (credential_id,) in rows if credential_id in among]


def check_answer(
    path: Path, rp: RelyingParty, *, challenge: bytes, allowed: list[bytes], credential: dict[str, Any]
) -> None:
    """Return only if one of these passkeys answered this challenge, at Jess's address, with the user verified."""
    try:
        credential_id = base64url_to_bytes(str(credential["rawId"]))
    except _REFUSED:
        raise PasskeyRefusedError from None
    with transaction(path) as db:
        found = (
            _ready(db)
            .execute("SELECT public_key, sign_count FROM passkeys WHERE credential_id = ?", (credential_id,))
            .fetchone()
        )
        if found is None or credential_id not in allowed:
            raise PasskeyRefusedError
        try:
            verified = verify_authentication_response(
                credential=credential,
                expected_challenge=challenge,
                expected_rp_id=rp.id,
                expected_origin=rp.origin,
                credential_public_key=found[0],
                credential_current_sign_count=found[1],
                require_user_verification=True,
            )
        except _REFUSED:
            raise PasskeyRefusedError from None
        db.execute(
            "UPDATE passkeys SET sign_count = ? WHERE credential_id = ?", (verified.new_sign_count, credential_id)
        )
