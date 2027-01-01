"""What a run holds that looks in one connected service alone: which one, and all it answered."""

from dataclasses import dataclass, field
from typing import Any
from uuid import UUID


@dataclass(frozen=True)
class ServiceSaid:
    # As the model calls the tool, and as the service does
    tool: str
    name: str
    arguments: dict[str, Any]
    # Whole, though a model reads the beginning of a long one
    text: str


@dataclass
class OneService:
    server_id: UUID
    answers: list[ServiceSaid] = field(default_factory=list)
