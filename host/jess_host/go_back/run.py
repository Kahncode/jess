"""One run of `jess go-back`: what it acts on, where each database is, and what Jess is to be told."""

from dataclasses import dataclass
from pathlib import Path

from jess_host.go_back.ports import Backups
from jess_host.go_back.request import Request
from jess_host.go_back.state import Stage, State, Store, Underway
from jess_host.update.context import Context
from jess_host.update.state import EVENTS_KEPT, Kind, timestamp


@dataclass
class GoBack:
    """One run: the updater's context, for the instance, the events and the journal, and what going back needs."""

    context: Context
    backups: Backups
    store: Store
    state: State

    @property
    def underway(self) -> Underway:
        if self.state.underway is None:
            msg = f"Going back is {self.state.stage} without one under way"
            raise RuntimeError(msg)
        return self.state.underway

    @property
    def database(self) -> Path:
        return self.context.instance.root / "db"

    @property
    def work(self) -> Path:
        return self.context.updates / "going-back" / self.underway.id

    @property
    def outgoing(self) -> Path:
        """Where the database in use goes, before it is known that the other one works."""
        return self.work / "left"

    @property
    def incoming(self) -> Path:
        undoes = self.underway.undoes
        return self.kept(undoes) if undoes else self.work / "db"

    def kept(self, left_id: str) -> Path:
        return self.context.updates / "left" / left_id

    def enter(self, stage: Stage) -> None:
        self.state.stage = stage
        self.store.save(self.state)

    def finished(self, outcome: str, *, until: float | None = None, reason: str | None = None) -> None:
        """Nothing is under way any more, and Jess is to be told: saved together."""
        done, state = self.underway, self.state
        self._tell(done.id, done.at, outcome, until, reason)
        state.underway = None
        self.enter(Stage.IDLE)

    def refused(self, request: Request, reason: str) -> None:
        self._tell(request.id, request.at, "failed", None, reason)
        self.store.save(self.state)
        self.context.record(Kind.FAILURE, f"Didn't go back: {reason}", error=True)

    def _tell(self, id_: str, at: str | None, outcome: str, until: float | None, reason: str | None) -> None:
        result = {
            "id": id_,
            "action": "go_back" if at else "undo",
            "outcome": outcome,
            "at": at,
            "undo_until": timestamp(until) if until else None,
            "reason": reason[:2000] if reason else None,
            "happened_at": timestamp(self.context.instance.now()),
        }
        self.state.unreported = [*self.state.unreported, result][-EVENTS_KEPT:]
