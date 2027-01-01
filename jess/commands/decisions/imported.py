"""What the Inbox shows beside the cards of what comes from elsewhere: an import (features §4b), and another agent of yours."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from jess.commands.items.common import ItemRef


class _Beside(BaseModel):
    model_config = ConfigDict(frozen=True)


class ImportPartBeside(_Beside):
    """A part of an import: where it comes from, and what a yes would make now (`GET /api/imports/parts/{part_id}`)."""

    kind: Literal["import_part"] = "import_part"
    import_id: UUID
    part_id: UUID
    # As you call it
    source: str
    part_kind: str
    # What it is about, in someone else's words
    title: str
    proposed: int
    skipped: int
    left_out: int
    # How many of its questions wait for an answer
    questions: int
    # Which part it is, from 1, of those gone through
    number: int
    of: int


class ImportBeside(_Beside):
    """An import that is gone through, and what came over: what the task to clean up would list."""

    kind: Literal["import"] = "import"
    import_id: UUID
    source: str
    kept: int


class AgentBeside(_Beside):
    """What an agent of yours added that waits for your yes: its words, as text."""

    kind: Literal["agent"] = "agent"
    key_id: UUID
    # As you named its key
    name: str
    items: list[ItemRef]
