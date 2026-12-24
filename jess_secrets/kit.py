"""
The recovery kit (tech §2.8, D62): what brings the vault back on a new server, as a text file.

Only the host writes it: `jess recovery-kit` runs `python -m jess secrets recovery-kit` in this container, as root, and
no route of the service answers with it. It holds the master key, the backup bucket once there is one, a version and its
date, and on its last line the check code: six random letters, new with every version, which prove that version was
saved. The vault keeps the version, the date and the code's hash, never the code.

A change of what the kit holds makes a new version, with no code until the kit is written (`changed`). Writing it again
gives the same kit when the last one written is given back, and otherwise a new version: its code can't be known again.
"""

import base64
import hashlib
import hmac
import secrets
import sqlite3
from datetime import UTC

from pydantic import ValidationError

from jess_secrets.errors import InvalidValueError, VaultError
from shared.secrets_contract import CODE_LENGTH, Bucket, RecoveryKit

SCHEMA = """CREATE TABLE IF NOT EXISTS recovery_kit (
    only INTEGER PRIMARY KEY CHECK (only = 1),
    version INTEGER NOT NULL,
    made_at TEXT NOT NULL,
    code_hash TEXT,
    saved_at TEXT
)"""
# No vowels, so no words, and no letter that reads as another
_LETTERS = "BCDFGHJKMNPQRSTVWXZ"
_FIRST_LINE = "Jess recovery kit"
_CODE_LINE = "Check code: "
_KEY = "Vault key"
_BUCKET = {"Bucket address": "address", "Bucket name": "name", "Bucket key ID": "key_id", "Bucket key": "key"}


class WrongCodeError(VaultError):
    """Not the check code of the current version: an old kit's, a mistyped one, or no kit was written yet."""


def bucket_of(value: str) -> Bucket:
    """A bucket's key as its secret holds it: with its address and name, all three needed to read the backups."""
    try:
        return Bucket.model_validate_json(value)
    except ValidationError:
        # Without its cause, which quotes the value
        raise InvalidValueError from None


def start(db: sqlite3.Connection, now: str) -> None:
    """The first version, made with the vault; nothing when there is one."""
    db.execute("INSERT OR IGNORE INTO recovery_kit (only, version, made_at) VALUES (1, 1, ?)", (now,))


def changed(db: sqlite3.Connection, now: str) -> None:
    """What the kit holds changed: a new version, not saved, whose code comes when it is written."""
    db.execute("UPDATE recovery_kit SET version = version + 1, made_at = ?, code_hash = NULL, saved_at = NULL", (now,))


def read(db: sqlite3.Connection) -> RecoveryKit:
    version, made_at, saved_at = db.execute("SELECT version, made_at, saved_at FROM recovery_kit").fetchone()
    return RecoveryKit(version=version, made_at=made_at, saved_at=saved_at)


def check(db: sqlite3.Connection, code: str, now: str) -> RecoveryKit:
    """Mark the current version saved, once, if this is its code."""
    if not _is_current(db, code):
        raise WrongCodeError
    db.execute("UPDATE recovery_kit SET saved_at = coalesce(saved_at, ?)", (now,))
    return read(db)


def write(db: sqlite3.Connection, key: bytes, bucket: Bucket | None, last: str, now: str) -> str:
    """The current kit, as text. `last`: the kit written before, if it is still there."""
    lines = last.strip().splitlines()
    code = lines[-1].removeprefix(_CODE_LINE).strip() if lines else ""
    if not _is_current(db, code):
        if _hash_of_current(db) is not None:
            changed(db, now)
        code = "".join(secrets.choice(_LETTERS) for _ in range(CODE_LENGTH))
        db.execute("UPDATE recovery_kit SET code_hash = ?", (_hash(read(db).version, code),))
    return _text(read(db), key, bucket, code)


def _hash_of_current(db: sqlite3.Connection) -> str | None:
    return db.execute("SELECT code_hash FROM recovery_kit").fetchone()[0]


def _is_current(db: sqlite3.Connection, code: str) -> bool:
    kept = _hash_of_current(db)
    return kept is not None and hmac.compare_digest(kept, _hash(read(db).version, code.upper()))


def _hash(version: int, code: str) -> str:
    return hashlib.sha256(f"{version}:{code}".encode()).hexdigest()


def _text(kit: RecoveryKit, key: bytes, bucket: Bucket | None, code: str) -> str:
    held = [(_KEY, base64.b64encode(key).decode())]
    if bucket is not None:
        held += [(name, getattr(bucket, part)) for name, part in _BUCKET.items()]
    return "\n".join(
        [
            _FIRST_LINE,
            f"Version {kit.version}, from {kit.made_at.astimezone(UTC):%d/%m/%Y}",
            "",
            "Keep this in your password manager. With your backups, it brings Jess back on a new server,",
            "your saved connections and keys included. Whoever has it can open them: show it to nobody.",
            "",
            *(f"{name}: {value}" for name, value in held),
            "",
            f"{_CODE_LINE}{code}",
            "",
        ]
    )


def read_text(text: str) -> tuple[bytes, Bucket | None] | None:
    """The master key, as written, and the bucket of a kit; None when it isn't a whole one. Spaces around lines go."""
    lines = [line.strip() for line in text.strip().splitlines()]
    if not lines or lines[0] != _FIRST_LINE or not lines[-1].startswith(_CODE_LINE.strip()):
        return None
    held = dict(line.split(": ", 1) for line in lines if ": " in line)
    if _KEY not in held:
        return None
    if not _BUCKET.keys() & held.keys():
        return held[_KEY].encode(), None
    try:
        return held[_KEY].encode(), Bucket.model_validate({part: held.get(name) for name, part in _BUCKET.items()})
    except ValidationError:
        return None
