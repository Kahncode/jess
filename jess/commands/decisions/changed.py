"""What the card of a change to a skill or a script shows beside it (features §17): what would be different."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class ChangeBeside(BaseModel, frozen=True):
    """A change to a skill or a script that waits for you, in plain words. Someone else's may have shaped them."""

    kind: Literal["change"] = "change"
    draft_id: UUID
    learned: Literal["script", "skill"]
    # Each has a page in the Brain. Empty: only what scripts share
    names: list[str]
    why: str
    different: str
    before: str
    after: str
    from_outside: bool
    # A release's, which changed the same lines as you
    of_release: bool
