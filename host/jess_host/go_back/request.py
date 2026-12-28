"""
What was confirmed with a passkey, as `secrets` writes it in its own folder (tech §2.8, D175).

Only `secrets` mounts vault/, and writes one when `jess` says a passkey confirmed it. It is read as something a container wrote all the
same: never through a link, bounded, and each part checked. An approval works once, and only while it is fresh.
"""

import json
import os
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from jess_host.update.ports import UpdateError

FILE = Path("vault") / "go-back.json"
FORMAT = 1
# Longer than an update that was under way when you confirmed may still take to finish: past it, you confirm again
FRESH_SECONDS = 15 * 60
_MAX_BYTES = 64 * 1024


@dataclass(frozen=True)
class Request:
    id: str
    approved_at: float
    # The moment to go back to, in ISO 8601; or the id of the going back to undo
    at: str | None = None
    undoes: str | None = None


def read(root: Path) -> Request | None:
    """The approval there is, None without one; raise UpdateError for one that can't be read."""
    try:
        fd = os.open(root / FILE, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    except FileNotFoundError:
        return None
    except OSError as error:
        msg = f"{root / FILE} can't be read: {error.strerror}"
        raise UpdateError(msg) from error
    with os.fdopen(fd, "rb") as file:
        try:
            return _parsed(json.loads(file.read(_MAX_BYTES)))
        except (OSError, ValueError, KeyError, TypeError) as error:
            msg = f"{root / FILE} isn't an approval: {type(error).__name__}"
            raise UpdateError(msg) from error


def discard(root: Path) -> None:
    (root / FILE).unlink(missing_ok=True)


def is_fresh(request: Request, now: float) -> bool:
    return 0 <= now - request.approved_at + 60 <= FRESH_SECONDS + 60


def moment(at: str) -> datetime:
    parsed = datetime.fromisoformat(at)
    if parsed.tzinfo is None:
        msg = "a time without its zone"
        raise ValueError(msg)
    return parsed


def _parsed(data: dict) -> Request:
    change = data["change"]
    if data["format"] != FORMAT or change["action"] not in {"go_back", "undo"}:
        msg = "another format"
        raise ValueError(msg)
    approved_at = moment(data["approved_at"]).timestamp()
    # Ids name folders: only as Python writes them
    request_id = str(uuid.UUID(data["id"]))
    if change["action"] == "go_back":
        return Request(request_id, approved_at, at=moment(change["at"]).isoformat())
    return Request(request_id, approved_at, undoes=str(uuid.UUID(change["undoes"])))
