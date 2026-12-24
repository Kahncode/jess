"""
What a condition on a calendar event keeps between its checks: the event as last seen, and once it fires, why.

Its title and place are kept short, to be said, with a digest of the whole to be compared: the state is a few KB at most.
"""

import hashlib
from collections.abc import Iterable
from datetime import date, datetime, time
from enum import StrEnum
from typing import Self
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import AwareDatetime, BaseModel, ConfigDict

from jess.commands.series.rules import comes_at
from jess.db.calendar_models import CalendarEventRow
from jess.providers.events import EventStatus
from jess.providers.writing import EventContent

_SAID_LENGTH = 100


class News(StrEnum):
    """Why the condition fired. Stored: never rename one."""

    ENDED = "ended"
    # Cancelled or deleted: the provider doesn't tell them apart
    GONE = "gone"
    TIME = "time"
    PLACE = "place"
    TITLE = "title"
    STATUS = "status"


def _said(text: str) -> str:
    """On one line, short, and never a link: a card shows it as Markdown, and it may be someone else's words."""
    line = " ".join(text.split()).replace("](", "] (")
    return line if len(line) <= _SAID_LENGTH else f"{line[: _SAID_LENGTH - 1].rstrip()}…"


def _digest(text: str) -> str:
    return hashlib.sha256(" ".join(text.split()).encode()).hexdigest()[:16]


class Seen(BaseModel):
    """An event as it was seen."""

    model_config = ConfigDict(frozen=True)

    starts_at: AwareDatetime | None
    ends_at: AwareDatetime | None
    starts_on: date | None
    ends_on: date | None
    title: str
    title_digest: str
    place: str
    place_digest: str
    status: EventStatus

    @classmethod
    def of(cls, event: CalendarEventRow | EventContent, status: EventStatus) -> Self:
        return cls(
            starts_at=event.starts_at,
            ends_at=event.ends_at,
            starts_on=event.starts_on,
            ends_on=event.ends_on,
            title=_said(event.title),
            title_digest=_digest(event.title),
            place=_said(event.place),
            place_digest=_digest(event.place),
            status=status,
        )

    def end(self, zone: ZoneInfo) -> datetime:
        """When it ends, its whole days as they are in this zone."""
        if self.ends_on is not None:
            return comes_at(self.ends_on, time(), zone)
        assert self.ends_at is not None  # noqa: S101 - at times, or on whole days
        return self.ends_at

    def news_since(self, before: Seen) -> set[News]:
        """What differs, of all that a condition watches."""
        same = {
            News.TIME: (self.starts_at, self.ends_at, self.starts_on, self.ends_on)
            == (before.starts_at, before.ends_at, before.starts_on, before.ends_on),
            News.PLACE: self.place_digest == before.place_digest,
            News.TITLE: self.title_digest == before.title_digest,
            News.STATUS: self.status == before.status,
        }
        return {news for news, unchanged in same.items() if not unchanged}


class EventState(BaseModel):
    """The state of an event's condition, kept as JSON."""

    model_config = ConfigDict(frozen=True)

    # None when the event was gone before it was ever seen
    seen: Seen | None
    # Its version then
    etag: str
    # Jess's last write of it that `seen` holds
    write: UUID | None = None
    # Its title or its place may be someone else's words, the title it had before included
    untrusted: bool
    # Why it fired, and the event before: none until then
    news: tuple[News, ...] = ()
    before: Seen | None = None

    @classmethod
    def of(cls, event: CalendarEventRow, write: UUID | None = None) -> Self:
        seen = Seen.of(event, EventStatus(event.status))
        return cls(seen=seen, etag=event.etag, write=write, untrusted=event.untrusted)

    def fired(self, news: Iterable[News], before: EventState | None = None) -> EventState:
        """Give this state with why the condition fires, in the order it is said."""
        was = before or self
        values = {"news": tuple(sorted(news, key=list(News).index)), "before": was.seen}
        return self.model_copy(update=values | {"untrusted": self.untrusted or was.untrusted})


# Of an event gone before it was ever seen: its condition came back, by an undo, without its state
NEVER_SEEN = EventState(seen=None, etag="", untrusted=True)


def event_state(saved: str | None) -> EventState | None:
    return None if saved is None else EventState.model_validate_json(saved)
