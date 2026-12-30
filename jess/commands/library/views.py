"""What the pages of a script and of a skill share."""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel


class PageVersion(BaseModel):
    """An earlier version, by the commit that holds it."""

    id: str
    at: datetime
    summary: str


class PageDecided(BaseModel):
    """What you decide of one, in its menu."""

    # The one space it is for. None: every space
    space_id: UUID | None
    pinned: bool
    # Only you change it
    locked: bool
