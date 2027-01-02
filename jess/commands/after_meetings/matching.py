"""
Whether notes are those of a meeting (features §5b): a model says where it found them, and code decides. Pure.

What it says of them must be in what the service answered, word for word. Then the time must be the meeting's, and the
title or the people too. Notes whose title is closer to that of another meeting at the same hour are that one's.
"""

import re
from collections.abc import Collection
from datetime import datetime, timedelta
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from jess.commands.after_meetings.meetings import Meeting
from jess.commands.captures.matching import closeness

# A recording starts before everyone is there, and an app may date its notes by when they were made
_EARLY, _LATE = timedelta(minutes=30), timedelta(minutes=30)
_LONGEST_WAIT = 24 * 60
# A name of fewer letters tells nobody apart
_SHORT = 3

_Words = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]


class NotesSaid(BaseModel):
    """What the model found in one service. The first four are of the notes; without `tool`, there are none yet."""

    model_config = ConfigDict(extra="forbid")
    # The tool whose answer holds the whole text of the notes, and exactly what it was given
    tool: str | None = None
    arguments: dict[str, Any] = {}
    # Copied from what the service answered: the title of the meeting, when it started, and who was there
    title: _Words = ""
    when: _Words = ""
    people: Annotated[list[_Words], Field(max_length=50)] = []
    # `when`, as a time
    starts_at: datetime | None = None
    # The service asked to wait before it is asked again
    wait_minutes: Annotated[int, Field(ge=1, le=_LONGEST_WAIT)] | None = None


def is_of(said: NotesSaid, answers: Collection[str], meeting: Meeting) -> bool:
    """`answers`: all that the service said."""
    there = _plain(" ".join(answers))
    if not said.when or any(_plain(each) not in there for each in (said.title, said.when, *said.people)):
        return False
    if (at := _time(said, meeting)) is None or not meeting.starts_at - _EARLY <= at <= meeting.ends_at + _LATE:
        return False
    its = closeness(said.title, meeting.title)
    another = max((closeness(said.title, each) for each in meeting.rivals), default=0)
    if another > its:
        return False
    # As close to both, the title tells nothing: the people must
    titled = bool(said.title) and its > another
    addresses = {each for one in said.people for each in _addresses(one)} - meeting.yours
    if addresses and not addresses & meeting.others.keys():
        return False
    return titled or bool(addresses) or any(_is_one(each, meeting) for each in said.people)


def _plain(text: str) -> str:
    return " ".join(text.replace("\\n", " ").casefold().split())


def _time(said: NotesSaid, meeting: Meeting) -> datetime | None:
    """As the service wrote it when code can read that, else as the model did. Without a zone, it is yours."""
    try:
        at = datetime.fromisoformat(said.when)
    except ValueError:
        at = said.starts_at
    return at.replace(tzinfo=meeting.zone) if at is not None and at.tzinfo is None else at


def _addresses(text: str) -> list[str]:
    return re.findall(r"[^\s<>,;:()\"]+@[^\s<>,;:()\"]+", text.lower())


def _is_one(name: str, meeting: Meeting) -> bool:
    """Whether a name is that of a guest: as you know them, or as their address spells it."""
    said = _names(name)
    return any(_same(said, _names(known or address.partition("@")[0])) for address, known in meeting.others.items())


def _names(text: str) -> set[str]:
    return {each for each in re.findall(r"[^\W\d_]+", text.lower()) if len(each) >= _SHORT}


def _same(one: set[str], other: set[str]) -> bool:
    """All the names of the shorter: "Ada" is Ada Example, and Ada Example isn't Ada Lind."""
    return bool(one and other) and (one <= other or other <= one)
