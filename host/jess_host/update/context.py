"""One run of the updater: the instance it acts on, and its state, saved before each step and after each event."""

import uuid
from dataclasses import dataclass, field
from pathlib import Path

from jess_host.update.ports import Instance
from jess_host.update.state import EVENTS_KEPT, Attempt, Kind, Phase, State, Store, timestamp

UPDATES = "updates"


def updates_folder(root: Path) -> Path:
    return root / UPDATES


@dataclass
class Context:
    instance: Instance
    store: Store
    state: State = field(default_factory=State)

    @classmethod
    def open(cls, instance: Instance, store: Store) -> Context:
        return cls(instance, store, store.load())

    @property
    def attempt(self) -> Attempt:
        if self.state.attempt is None:
            msg = f"The updater's state is {self.state.phase} without an update under way"
            raise RuntimeError(msg)
        return self.state.attempt

    @property
    def updates(self) -> Path:
        """The updater's own folder, root's alone: its state, the staged releases and the snapshots."""
        return updates_folder(self.instance.root)

    @property
    def snapshots(self) -> Path:
        return self.updates / "snapshots"

    def snapshot_folder(self) -> Path | None:
        name = self.attempt.snapshot
        return self.snapshots / name if name else None

    def enter(self, phase: Phase) -> None:
        """Save the phase before its first change, so an interruption resumes from here."""
        self.state.phase = phase
        self.store.save(self.state)

    def record(self, kind: Kind, message: str, *, error: bool = False) -> None:
        """An event, in the status file and the system journal."""
        self.state.record(kind, message, self.instance.now())
        self.store.save(self.state)
        self.instance.journal(message, error=error)

    def outcome(self, outcome: str, reason: str | None = None) -> None:
        """The update's outcome, in the status file, and in the results Jess is told of."""
        attempt = self.attempt
        at = timestamp(self.instance.now())
        self.state.last_update = {
            "at": at,
            "from": attempt.previous.version,
            "to": attempt.target.version,
            "outcome": outcome,
            **({"reason": reason} if reason else {}),
        }
        self.state.reported_failure = None
        self.tell(outcome, attempt.target.version, attempt.previous.version, attempt.notes, reason)

    def tell(self, outcome: str, version: str, before: str, notes: str, reason: str | None) -> None:
        """A result for Jess, sent with the others at the end of the run, and again until Jess has it."""
        result = {
            "id": str(uuid.uuid4()),
            "outcome": outcome,
            "version": version,
            "from_version": before,
            "notes": notes,
            "reason": reason[:2000] if reason else None,
            "happened_at": timestamp(self.instance.now()),
        }
        # Bounded, as the events are: before Jess has a user, none is taken
        self.state.unreported = [*self.state.unreported, result][-EVENTS_KEPT:]
