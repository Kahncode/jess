"""What the Inbox shows beside the card that offers to go through a thread of emails."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class ThreadBeside(BaseModel, frozen=True):
    """The thread, as far as Jess knows it: who is in it, and since when."""

    kind: Literal["thread"] = "thread"
    # Someone else's words
    people: list[str]
    emails: int
    first_at: datetime
    last_at: datetime
