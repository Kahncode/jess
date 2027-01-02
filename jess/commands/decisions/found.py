"""What the Inbox shows beside the card of something Jess found to connect (features §18b)."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class FoundBeside(BaseModel):
    """What Jess found to connect (`GET /api/mcp/found/{id}`), and the chat it was found in."""

    model_config = ConfigDict(frozen=True)

    kind: Literal["found_connection"] = "found_connection"
    found_id: UUID
    chat_id: UUID | None
