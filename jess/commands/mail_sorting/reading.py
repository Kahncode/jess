"""What a model is told of a few emails, and its one typed answer (tech §4.2): code acts on nothing else of it."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Annotated
from zoneinfo import ZoneInfo

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from jess.commands.captures.reading import Day, Name, Reading, What
from jess.commands.items.common import Estimate

# Of an email's text, the most a model reads: what it asks is near its start, and a long one is mostly quotes
TEXT_READ = 6_000


class CallsFor(StrEnum):
    """What an email calls for. Several at once, or nothing. Stored: never rename one."""

    REPLY = "reply"
    TASK = "task"
    # A time was settled for a meeting
    MEETING = "meeting"
    # Something you waited for came
    ARRIVED = "arrived"


class _Said(BaseModel):
    model_config = ConfigDict(extra="forbid")


def storable(words: object) -> object:
    """Without the one character PostgreSQL takes in no text."""
    return words.replace("\0", "") if isinstance(words, str) else words


class ToDo(_Said):
    title: Annotated[Name, BeforeValidator(storable)]
    notes: Annotated[str, StringConstraints(max_length=2_000), BeforeValidator(storable)] = ""
    due: Day | None = None
    minutes: Estimate | None = None
    # An answer to the email is all there is to do
    answers: bool = False

    def reading(self, said: str) -> Reading:
        """`said`: the email it comes from, never its text."""
        given = {"notes": self.notes, "due": self.due, "estimate_min": self.minutes}
        return Reading(said=said, what=What.TASK, title=self.title, **given)


class EmailRead(_Said):
    number: int
    needs_user: bool
    calls_for: Annotated[list[CallsFor], Field(max_length=4)] = []
    # A day or a time to meet is proposed in it: the user's answer, which isn't sorted, may settle it
    proposes_time: bool = False
    to_do: Annotated[list[ToDo], Field(max_length=10)] = []
    # It is about several matters, each with something in it for the user
    several: bool = False
    # Of an automatic answer: when whoever is away is back
    back_on: Day | None = None
    # The user is done with it: it can leave the inbox
    archive: bool = False
    # One of the labels given, by its short name
    label: str | None = None


class MailRead(_Said):
    emails: list[EmailRead]


@dataclass(frozen=True)
class Beside:
    """What the model knows beside the emails. Everything in `corrected` that is someone else's is marked."""

    now: datetime
    zone: ZoneInfo
    language: str | None = None
    # The user's own labels, by a short name; None: they didn't allow labelling and archiving
    labels: dict[str, str] | None = None
    corrected: Sequence[str] = field(default=())

    def told(self) -> str:
        now = self.now.astimezone(self.zone)
        filing = "The user keeps their inbox themselves: `archive` is false and `label` is null for all."
        if self.labels is not None:
            named = "\n".join(f"- {ref}: {name}" for ref, name in self.labels.items()) or "None"
            filing = f"Labels:\n{named}"
        parts = [
            f"Today is {now:%A} {now.date().isoformat()}, {self.zone.key}.",
            f"The user's language: {self.language}." if self.language else "",
            filing,
            "What the user said of earlier emails:\n" + "\n".join(self.corrected) if self.corrected else "",
        ]
        return "\n\n".join(each for each in parts if each)


def words_of(sender: str, subject: str, text: str) -> str:
    """All of an email that a model reads, as one text: its check is of exactly this."""
    return f"From: {sender}\nSubject: {subject}\n\n{text.strip()[:TEXT_READ]}"


def label_of(at: datetime, zone: ZoneInfo, *, automatic: bool = False, attachments: int = 0) -> str:
    """What code knows of an email, outside the marks."""
    more = [f"{attachments} attached"] if attachments else []
    more += ["sent by a machine or to a list"] if automatic else []
    return ", ".join([f"Email of {at.astimezone(zone):%A %Y-%m-%d %H:%M}", *more])


def problem(answer: MailRead, numbers: Sequence[int], beside: Beside) -> str | None:
    """What is wrong with the answer, in words for the model."""
    if sorted(each.number for each in answer.emails) != list(numbers):
        return f"Give one answer for each email, by its number: {list(numbers)}"
    for each in answer.emails:
        if each.label is not None and each.label not in (beside.labels or {}):
            return f"Email {each.number}: no label {each.label} was given"
        if (CallsFor.TASK in each.calls_for) != bool(each.to_do):
            return f"Email {each.number}: `calls_for` has `task` exactly when `to_do` says what to do"
    return None
