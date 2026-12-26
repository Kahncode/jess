"""An email in the two groups of the card about a day's mail (features §14)."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class DayEmail(BaseModel, frozen=True):
    """An email as it was sorted. Its people and subject are someone else's words."""

    id: UUID
    sender: str | None
    sender_name: str
    subject: str
    at: datetime
