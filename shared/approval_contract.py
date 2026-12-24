"""
What `jess` and the `secrets` container say to each other about going back to a time (tech §2.8, D75).

Going back needs a fresh passkey answer, which `secrets` checks against the public keys it keeps itself: `jess`, which a
page or a document could one day turn against you, only carries the question to your browser and the answer back. The
host updater takes the approval from `secrets` alone (`Approved`, a file in its folder).
"""

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Any
from uuid import UUID

from pydantic import AwareDatetime, Base64UrlBytes, Field, model_validator

from shared.secrets_contract import Data

# In `secrets`' own folder, vault/, which no other container mounts: the updater waits for it
APPROVED_FILE = "go-back.json"
FORMAT = 1

CredentialId = Annotated[Base64UrlBytes, Field(max_length=1023)]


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


class NewPasskey(Data):
    """A passkey just created in Jess: trusted to confirm only when the server asked for it (`jess setup-code`)."""

    user: UUID
    credential_id: CredentialId
    public_key: Annotated[Base64UrlBytes, Field(max_length=4096)]


class Trusted(Data):
    trusted: bool


class AskApproval(Data):
    user: UUID
    change: Change
    # The passkeys Jess still has: one removed there confirms nothing any more
    passkeys: Annotated[list[CredentialId], Field(max_length=200)]


class Question(Data):
    """What the browser passes to `navigator.credentials.get()`, as JSON."""

    id: UUID
    options: dict[str, Any]


class PasskeyAnswer(Data):
    credential: dict[str, Any]


class Approved(Data):
    """An approval, as the updater reads it: once, and only while it is fresh."""

    format: int = FORMAT
    id: UUID
    change: Change
    approved_at: datetime
