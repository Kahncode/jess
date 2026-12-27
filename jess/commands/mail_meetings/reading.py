"""What a model is told of a thread that may settle a meeting, and its one typed answer (tech §4.2)."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from datetime import time as clock_time
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from jess.commands.own_events.saying import plain
from jess.providers.mail import Email

# Of a thread, the last emails, and of each the start: what was agreed is there, and the rest is mostly quotes
EMAILS_READ, TEXT_READ = 8, 3_000
type Detail = Literal["day", "time", "length", "place"]
# In the order they are asked
DETAILS: dict[str, Detail] = {"day": "day", "time": "time", "length": "length", "place": "place"}
type _Words = Annotated[str, BeforeValidator(lambda words: plain(words) if isinstance(words, str) else words)]
type _Line = Annotated[_Words, StringConstraints(max_length=200)]


class AgreedMeeting(BaseModel):
    """Code works out the moment: the model only says what the emails do."""

    model_config = ConfigDict(extra="forbid")
    # Everyone agreed to meet, and to when
    settled: bool
    title: _Line = ""
    day: date | None = None
    time: clock_time | None = None
    # Whose clocks the time is on, when the emails say so: `America/New_York`
    zone: Annotated[str, StringConstraints(max_length=64)] | None = None
    minutes: Annotated[int, Field(ge=5, le=1440)] | None = None
    place: _Line = ""
    # Said in two ways, or in one that may be read in two
    unclear: Annotated[list[Detail], Field(max_length=4)] = []


@dataclass(frozen=True)
class Letters:
    """The end of a thread, as the model reads it."""

    words: str
    # What code knows of each email, outside the marks
    dates: str


def letters_of(emails: Sequence[Email], zone: ZoneInfo) -> Letters:
    words, dates = list[str](), list[str]()
    for number, each in enumerate(emails[-EMAILS_READ:], start=1):
        head, sender = each.headers, each.headers.sender
        who = f"{sender.name} ({sender.address})" if sender else "nobody named"
        text = "\n".join(part.text for part in each.text).strip()[:TEXT_READ]
        words.append(f"Email {number}\nFrom: {who}\nSubject: {head.subject}\n\n{text}")
        by = ", from the user" if head.sent else ""
        dates.append(f"- Email {number}: {head.at.astimezone(zone):%A %Y-%m-%d %H:%M}{by}")
    return Letters("\n\n".join(words), "\n".join(dates))


def told(letters: Letters, now: datetime, zone: ZoneInfo) -> str:
    today = now.astimezone(zone)
    return f"Today is {today:%A} {today.date().isoformat()}, {zone.key}.\n\nWhen each was sent:\n{letters.dates}"


def problem(said: AgreedMeeting) -> str | None:
    """What is wrong with the answer, in words for the model."""
    if not said.settled:
        return None
    if not said.title:
        return "Give the meeting a `title`"
    if said.time is not None and said.time.tzinfo is not None:
        return "`time` has no offset: name the time zone in `zone`"
    if said.zone is not None and not is_zone(said.zone):
        return "`zone` is a name such as America/New_York, or null"
    return None


def unclear_in(said: AgreedMeeting) -> list[Detail]:
    """What has to be asked, in that order: no day or no time is unclear too."""
    missing = {name for name, value in (("day", said.day), ("time", said.time)) if value is None}
    return [each for each in DETAILS.values() if each in missing or each in said.unclear]


def is_zone(name: str) -> bool:
    try:
        ZoneInfo(name)
    except (ValueError, OSError):  # fmt: skip
        return False
    return True
