"""What a model is told before a meeting, and its one typed answer (tech §4.2): each line names the text it comes from."""

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

from jess.commands.meeting_notes.gathering import OpenItem
from jess.commands.meeting_notes.views import NoteLine, NoteSource
from jess.db.calendar_models import CalendarEventRow
from jess.db.mail_models import EmailRow

# Of each text, the most a model reads
_READ = 4_000


def _storable(words: object) -> object:
    """Without the one character PostgreSQL takes in no text."""
    return words.replace("\0", "") if isinstance(words, str) else words


class LineRead(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[
        str, BeforeValidator(_storable), StringConstraints(strip_whitespace=True, min_length=1, max_length=300)
    ]
    source: int


class NotesRead(BaseModel):
    model_config = ConfigDict(extra="forbid")
    about: Annotated[list[LineRead], Field(max_length=3)] = []
    open: Annotated[list[LineRead], Field(max_length=8)] = []


def words_of_event(event: CalendarEventRow, others: Sequence[str]) -> str:
    parts = [
        f"Title: {event.title}",
        f"Place: {event.place}" if event.place else "",
        f"With: {', '.join(others[:20])}",
        event.description.strip(),
    ]
    return "\n".join(each for each in parts if each)[:_READ]


def words_of_email(row: EmailRow, text: str) -> str:
    who = f"From: {row.sender_name} ({row.sender})" if not row.sent else f"To: {', '.join(row.to_addresses[:20])}"
    return f"{who}\nSubject: {row.subject}\n\n{text.strip()[:_READ]}"


def words_of_item(item: OpenItem) -> str:
    return item.title + (f" (due {item.due})" if item.due else "")


def label_of_email(row: EmailRow, zone: ZoneInfo) -> str:
    whose = "you, the assistant's user, wrote" if row.sent else "they wrote"
    return f"An email {whose}, {row.at.astimezone(zone):%A %Y-%m-%d %H:%M}"


def beside(now: datetime, zone: ZoneInfo, language: str | None, starts_at: datetime, items: Mapping[int, str]) -> str:
    """`items`: the user's own open tasks with these people, in the user's words, by number."""
    here = now.astimezone(zone)
    listed = "\n".join(f"Number {number}. An open task: {words}" for number, words in items.items())
    parts = [
        f"Today is {here:%A} {here.date().isoformat()}. The meeting is at {starts_at.astimezone(zone):%H:%M}.",
        f"The user's language: {language}." if language else "",
        listed,
    ]
    return "\n\n".join(each for each in parts if each)


def problem(answer: NotesRead, numbers: Sequence[int]) -> str | None:
    """What is wrong with the answer, in words for the model."""
    for each in (*answer.about, *answer.open):
        if each.source not in numbers:
            return f"Each `source` is the number of a text you were given: {sorted(numbers)}, not {each.source}"
    return None


def lines(said: Sequence[LineRead], sources: Mapping[int, NoteSource]) -> list[NoteLine]:
    return [NoteLine(text=each.text, source=sources[each.source]) for each in said]
