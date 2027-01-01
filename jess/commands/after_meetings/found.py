"""Notes that a place gave for a meeting."""

from dataclasses import dataclass
from uuid import UUID


@dataclass(frozen=True)
class Notes:
    connection_id: UUID
    # How that place gives them again (`jess.commands.going_through.meeting_text`)
    external_id: str
    name: str
    link: str | None
    space_id: UUID
    # Whole
    text: str
    # You chose a copy for where they are
    copied: bool


@dataclass(frozen=True)
class Looked:
    """What one place answered. `wait_minutes`: it asked not to be asked again before."""

    notes: Notes | None = None
    wait_minutes: int = 0
