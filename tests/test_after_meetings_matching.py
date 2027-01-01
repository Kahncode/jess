"""Which notes are those of a meeting (features §5b): what a model says of them, held to the event."""

from datetime import UTC, datetime
from typing import Any
from uuid import uuid7
from zoneinfo import ZoneInfo

import pytest

from jess.commands.after_meetings.matching import NotesSaid, is_of
from jess.commands.after_meetings.meetings import Meeting

BRUSSELS = ZoneInfo("Europe/Brussels")
MEETING = Meeting(
    key="",
    event_id=uuid7(),
    title="Kitchen plans",
    untrusted=False,
    starts_at=datetime(2027, 1, 4, 10, tzinfo=UTC),
    ends_at=datetime(2027, 1, 4, 11, tzinfo=UTC),
    zone=BRUSSELS,
    others={"ada@example.com": "Ada Example", "tom.lind@example.net": ""},
    yours=frozenset({"you@example.com"}),
    copies=(),
    rivals=("Budget review", "Kitchen budget plans", "Garden plans"),
)
ITS = {"title": "Kitchen plans", "when": "2027-01-04T10:02:00Z", "people": ["Ada Example"]}


@pytest.mark.parametrize(
    ("said", "taken"),
    [
        ({}, True),
        # The app gave it a title of its own
        ({"title": "Untitled"}, True),
        ({"title": "", "people": ["Tom Lind"]}, True),
        ({"title": "Untitled", "people": []}, False),
        ({"title": "Untitled", "people": ["Mallory"]}, False),
        # With one of its guests, and the title of the other one you have then
        ({"title": "Budget review"}, False),
        # Most of its words are this one's, and it is the other's
        ({"title": "Kitchen budget plans", "people": ["Mallory"]}, False),
        ({"title": "Kitchen budget plans, January"}, False),
        # As close to both: the people tell
        ({"title": "Plans", "people": ["Mallory"]}, False),
        ({"title": "Plans"}, True),
        # Its title, with other people alone
        ({"people": ["eve@example.org", "you@example.com"]}, False),
        # Without a zone it is yours, an hour ahead of UTC
        ({"when": "2027-01-04T11:05"}, True),
        ({"when": "2027-01-04T10:05"}, False),
        ({"when": "2027-01-03T10:00:00Z"}, False),
        ({"when": "4 January, 11:05", "starts_at": "2027-01-04T10:05:00Z"}, True),
        ({"when": ""}, False),
    ],
)
def test_notes_are_a_meetings_by_its_time_and_its_title_or_people(said: dict[str, Any], *, taken: bool) -> None:
    found = NotesSaid.model_validate(ITS | said)
    assert is_of(found, [" ".join([found.title, found.when, *found.people])], MEETING) is taken


@pytest.mark.parametrize("missing", ["title", "when", "people"])
def test_what_the_service_did_not_say_counts_for_nothing(missing: str) -> None:
    answer = " ".join(str(each) for name, each in ITS.items() if name != missing)
    assert not is_of(NotesSaid.model_validate(ITS), [answer], MEETING)
