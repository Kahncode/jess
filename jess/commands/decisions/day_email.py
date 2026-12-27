"""The card about a day's mail (features §14): its emails in two groups, and what you taught the sorting."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class DayEmail(BaseModel, frozen=True):
    """An email as it was sorted. Its people and subject are someone else's words."""

    id: UUID
    sender: str | None
    sender_name: str
    subject: str
    at: datetime
    # `reply`, `task`, `meeting`, `arrived`: what it calls for, as Jess sorted it
    calls_for: list[str]
    # What you said of it; None: nothing, or as Jess did
    corrected: bool | None


class Learned(BaseModel, frozen=True):
    """A correction of yours. Its sender's name is someone else's words."""

    sender: str
    matters: bool
    at: datetime


class MailDayBeside(BaseModel, frozen=True):
    """How a day's mail was sorted, in two groups, with what you corrected already."""

    kind: Literal["mail_day"] = "mail_day"
    needs_you: list[DayEmail]
    rest: list[DayEmail]
    # The latest of each sender, the newest first
    learned: list[Learned]
