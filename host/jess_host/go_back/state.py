"""
How far going back got, saved before each step: an interruption is finished or returned from at the next start.

`updates/go-back.json` is root's alone, as the updater's own state is.
"""

import json
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from pathlib import Path

from jess_host.update.state import write_file

STATE_FILE = "go-back.json"
FORMAT = 1


class Stage(StrEnum):
    IDLE = "idle"
    PREPARING = "preparing"  # the database of then is being restored beside the one in use: nothing changed yet
    SWAPPING = "swapping"  # Jess is stopped: the databases change places, the files go back, Jess starts and is checked
    FINISHING = "finishing"  # healthy: the pause is lifted, and what was left is put away
    RETURNING = "returning"  # it failed: back to the database and the files that were left


@dataclass
class Underway:
    """One going back, or the undoing of one: `at` or `undoes`."""

    id: str
    at: str | None
    undoes: str | None
    version: str  # the release that runs, which it never changes
    # The data repository's commit that holds everything as it was just before
    commit: str | None = None
    reason: str | None = None  # why it is being returned from


@dataclass(frozen=True)
class Left:
    """A database Jess went back from, in `updates/left/<id>/`, and the data repository's commit of that moment."""

    id: str
    commit: str
    until: float


@dataclass
class State:
    stage: Stage = Stage.IDLE
    underway: Underway | None = None
    left: list[Left] = field(default_factory=list)  # the newest last: only that one can be undone
    last: str | None = None  # the last approval taken, which is never taken again
    # Results Jess hasn't confirmed yet, sent again at each run until it has
    unreported: list[dict[str, str | None]] = field(default_factory=list)


class Store:
    def __init__(self, folder: Path) -> None:
        self.path = folder / STATE_FILE

    def load(self) -> State:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return State()
        if data.get("format") != FORMAT:
            msg = f"The state of going back has format {data.get('format')!r}, not {FORMAT}"
            raise ValueError(msg)
        return State(
            stage=Stage(data["stage"]),
            underway=Underway(**data["underway"]) if data["underway"] else None,
            left=[Left(**each) for each in data["left"]],
            last=data["last"],
            unreported=data["unreported"],
        )

    def save(self, state: State) -> None:
        write_file(self.path, json.dumps({"format": FORMAT, **asdict(state)}, indent=2) + "\n", 0o600, None)
