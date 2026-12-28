"""What the Inbox shows of a thread of emails: on the card that offers to go through it, and on what was found in it."""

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


class ThreadRead(BaseModel, frozen=True):
    """A thread as the run that went through it read it, the emails Jess keeps no row of included."""

    emails: int
    first_at: datetime
    last_at: datetime
