"""
What `jess` and the `secrets` container say to each other about going back to a time (tech §2.8, D175).

`jess` checks the passkey's answer, then `secrets` writes the approval in its own folder, the one place the host updater
takes it from (`Approved`).
"""

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import AwareDatetime, model_validator

from shared.secrets_contract import Data

# In `secrets`' own folder, vault/, which no other container mounts: the updater waits for it
APPROVED_FILE = "go-back.json"
FORMAT = 1


class Action(StrEnum):
    GO_BACK = "go_back"
    UNDO = "undo"


class Change(Data):
    """What is confirmed: going back to a time, or undoing the one with this id."""

    action: Action
    at: AwareDatetime | None = None
    undoes: UUID | None = None

    @model_validator(mode="after")
    def _one_of_them(self) -> Change:
        if (self.at is None, self.undoes is None) != (self.action is Action.UNDO, self.action is Action.GO_BACK):
            msg = "going back needs `at` alone, undoing it `undoes` alone"
            raise ValueError(msg)
        return self


class Approve(Data):
    """A passkey confirmed this change. `id`: of the question it answered."""

    id: UUID
    change: Change


class Approved(Data):
    """An approval, as the updater reads it: once, and only while it is fresh."""

    format: int = FORMAT
    id: UUID
    change: Change
    approved_at: datetime
