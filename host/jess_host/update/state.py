"""
The updater's state, and the status file that `jess status` reads. Jess hears of each result through the admin API.

The state is written before each step, so that an interrupted update is finished or rolled back at the next start
(tech §1.10).

`updates/state.json` is root's alone. `status.json`, at the instance's root, is the part people and Jess may read:
the versions, the last update, the recent events and the recovery steps. Neither ever holds a secret.
"""

import json
import os
import tempfile
import time
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

from jess_host.update.ports import Release

FORMAT = 1
EVENTS_KEPT = 50
STATE_FILE = "state.json"
STATUS_FILE = "status.json"


class Phase(StrEnum):
    IDLE = "idle"
    PAUSING = "pausing"  # the pause is being set: nothing else changed yet
    SNAPSHOT = "snapshot"  # read-only, the snapshot is being taken
    SWITCHING = "switching"  # the snapshot is complete: the new release is installed, started and checked
    FINISHING = "finishing"  # the new release is healthy: its host tools are linked, the pause lifted
    ROLLING_BACK = "rolling_back"
    ROLLBACK_FAILED = "rollback_failed"  # Jess is stopped and the snapshot kept, until a person recovers it


class Kind(StrEnum):
    UPDATE = "update"
    ROLLBACK = "rollback"
    REPAIR = "repair"
    FAILURE = "failure"
    INFO = "info"


@dataclass(frozen=True)
class Event:
    at: str
    kind: Kind
    message: str


@dataclass
class Attempt:
    """The update under way: from which release to which, its snapshot, and the self-check's failures before."""

    previous: Release
    target: Release
    started_at: str
    baseline: list[str] = field(default_factory=list)
    snapshot: str | None = None
    reason: str | None = None  # why it is being rolled back
    notes: str = ""  # the target's release notes, as plain text, for the result Jess is told


@dataclass
class State:
    phase: Phase = Phase.IDLE
    attempt: Attempt | None = None
    current: Release | None = None
    previous: Release | None = None
    failed: list[str] = field(default_factory=list)  # releases that failed here: never tried again
    last_update: dict[str, str] | None = None
    events: list[Event] = field(default_factory=list)
    recovery: list[str] = field(default_factory=list)  # what a person does after a failed rollback
    skipped: list[str] = field(default_factory=list)  # releases skipped on their card: never offered again
    # Results Jess hasn't confirmed yet, sent again at each run until it has: it records each once, by its id
    unreported: list[dict[str, str | None]] = field(default_factory=list)
    # The release whose failure to install, before any pause, Jess was told of: told once, not every night
    reported_failure: str | None = None

    def record(self, kind: Kind, message: str, at: float) -> Event:
        event = Event(timestamp(at), kind, message)
        self.events = [*self.events, event][-EVENTS_KEPT:]
        return event


def timestamp(at: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at))


def _release(data: dict[str, Any] | None) -> Release | None:
    return Release(data["version"], data["image"]) if data else None


def from_json(text: str) -> State:
    data = json.loads(text)
    if data.get("format") != FORMAT:
        msg = f"The updater's state has format {data.get('format')!r}, not {FORMAT}"
        raise ValueError(msg)
    attempt = data.get("attempt")
    return State(
        phase=Phase(data["phase"]),
        attempt=Attempt(
            previous=Release(**attempt["previous"]),
            target=Release(**attempt["target"]),
            started_at=attempt["started_at"],
            baseline=list(attempt["baseline"]),
            snapshot=attempt["snapshot"],
            reason=attempt["reason"],
            notes=attempt.get("notes", ""),
        )
        if attempt
        else None,
        current=_release(data.get("current")),
        previous=_release(data.get("previous")),
        failed=list(data.get("failed", [])),
        last_update=data.get("last_update"),
        events=[Event(event["at"], Kind(event["kind"]), event["message"]) for event in data.get("events", [])],
        recovery=list(data.get("recovery", [])),
        skipped=list(data.get("skipped", [])),
        unreported=list(data.get("unreported", [])),
        reported_failure=data.get("reported_failure"),
    )


def to_json(state: State) -> str:
    return json.dumps({"format": FORMAT, **asdict(state)}, indent=2) + "\n"


def status(state: State) -> str:
    """The status file: what `jess status` shows."""
    data = asdict(state)
    summary = {
        "format": FORMAT,
        "phase": data["phase"],
        "current": data["current"],
        "previous": data["previous"],
        "updating_to": data["attempt"]["target"] if state.attempt else None,
        "failed_releases": data["failed"],
        "skipped_releases": data["skipped"],
        "last_update": data["last_update"],
        "recovery": data["recovery"],
        "events": data["events"],
    }
    return json.dumps(summary, indent=2) + "\n"


class Store:
    """Reads and writes the state; each write replaces the file atomically, and the status file with it."""

    def __init__(self, folder: Path, status_path: Path, status_group: int | None = None) -> None:
        self.path = folder / STATE_FILE
        self.status_path = status_path
        self.status_group = status_group

    def load(self) -> State:
        try:
            text = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return State()
        return from_json(text)

    def save(self, state: State) -> None:
        write_file(self.path, to_json(state), 0o600, None)
        # Readable by the jess group: the owner
        write_file(self.status_path, status(state), 0o640, self.status_group)


def write_file(path: Path, content: str, mode: int, group: int | None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            os.fchmod(file.fileno(), mode)
            if group is not None:
                os.fchown(file.fileno(), 0, group)
            file.write(content)
            file.flush()
            os.fsync(file.fileno())
        Path(name).replace(path)
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise
