"""The model benchmark's cases for email, follow-ups and briefings: how code judges their answers, and that Jess's own calls run."""

import sys
from pathlib import Path

import httpx2
import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

from benchmark.briefing_cases import BriefingCase
from benchmark.thread_cases import MeetingCase, NotesCase
from benchmark.writing_cases import EditCase, HabitsCase
from model_benchmark import KEY, main

from jess.commands.mail_meetings.reading import AgreedMeeting
from jess.commands.meeting_notes.reading import NotesRead
from jess.commands.routines.word_run import Worded
from jess.commands.writing.corrections import Changes
from jess.commands.writing.seen import HabitsRead
from tests.fake_openrouter import KEY as ACCEPTED
from tests.fake_openrouter import LARGE, FakeOpenRouter, calls

LETTER = {"at": "2027-01-04T10:00:00+01:00", "name": "Ada", "address": "ada@example.com", "subject": "x", "text": "x"}
NAMED = {"name": "a-case", "language": "en"}


@pytest.mark.parametrize(
    ("changed", "why"),
    [
        ({}, ""),
        ({"zone": "America/Detroit"}, ""),
        ({"zone": None}, "zone None"),
        ({"time": "16:00"}, "time 16:00:00"),
        ({"unclear": ["place"]}, "unclear: place"),
        ({"time": None}, "time None; unclear: time"),
        ({"settled": False}, "no meeting"),
    ],
)
def test_how_an_agreed_meeting_is_judged(changed: dict[str, object], why: str) -> None:
    agreed = {"day": "2027-01-07", "time": "15:00", "zone": "America/New_York"}
    case = MeetingCase.model_validate(NAMED | {"now": LETTER["at"], "emails": [LETTER], "agreed": agreed})
    answer = {"settled": True, "title": "The plans"} | agreed | changed

    assert case.judge(AgreedMeeting.model_validate(answer)).why == why


@pytest.mark.parametrize(
    ("line", "why"),
    [
        ({"text": "Ada sends the oven's price", "source": 1}, ""),
        ({"text": "Ada sends the oven's price", "source": 2}, 'nothing open about "oven" from E1'),
        ({"text": "The oven, and the sink", "source": 1}, 'says "sink"'),
    ],
)
def test_how_notes_are_judged(line: dict[str, object], why: str) -> None:
    meeting = {"title": "Plans", "at": LETTER["at"], "guests": ["ada@example.com"]}
    given = {"now": LETTER["at"], "meeting": meeting, "emails": [LETTER], "tasks": {"Measure": None}}
    expected = {"open": [{"says": "oven", "source": "E1"}], "never": ["sink"]}
    case = NotesCase.model_validate(NAMED | given | expected)

    assert case.judge(NotesRead.model_validate({"open": [line]})).why == why


@pytest.mark.parametrize(
    ("everywhere", "place", "why"),
    [
        ("Keep it short, and to the point.", "Sign off with 'Cheers'.", ""),
        (
            "Keep it short. Sign off with 'Cheers'.",
            "Open with the answer.",
            "says Cheers of no place; says Cheers of everywhere",
        ),
        ("Keep it short, and to the point.", "Sign off with 'Cheers', as to Nora.", 'repeats "Nora"'),
    ],
)
def test_how_habits_are_judged(everywhere: str, place: str, why: str) -> None:
    emails = [{"to": "P1", "text": "Hi Nora,\nYes.\nCheers,\nSam"}, {"to": "P2", "text": "Dear Tom,\nNo.\nSam"}]
    given = {"emails": emails, "people": ["Nora", "Tom"], "signed": "Sam", "places": ["Cheers"]}
    case = HabitsCase.model_validate(NAMED | given)
    answer = {"everywhere": everywhere, "places": [{"name": "Friends", "text": place}]}

    assert case.judge(HabitsRead.model_validate(answer)).why == why


@pytest.mark.parametrize(
    ("expected", "change", "why"),
    [
        ({"new": ["Thanks"]}, {"known": None, "line": "Sign off with 'Thanks'."}, ""),
        ({}, {"known": None, "line": "Say Friday."}, 'a new line, "Say Friday."'),
        ({"known": [1]}, {"known": 1, "line": "x"}, ""),
        ({"known": [1]}, {"known": 2, "line": "x"}, "the changes made again: [2]"),
    ],
)
def test_how_an_edit_is_judged(expected: dict[str, object], change: dict[str, object], why: str) -> None:
    case = EditCase.model_validate(NAMED | {"noted": ["One", "Two"], "wrote": "a", "yours": "b"} | expected)

    assert case.judge(Changes.model_validate({"changes": [change]})).why == why


@pytest.mark.parametrize(
    ("line", "why"),
    [
        ("Call the bank at {{time:2027-01-04T14:30}}. Then the note to Ada.", ""),
        ("The bank is at {{time:2027-01-04T15:30}}.", 'makes up "{{time:2027-01-04T15:30}}"'),
        ("Call the bank for the 42 tiles.", 'makes up "42"'),
        ("Call the bank with Nora.", 'names "Nora"'),
        ("Call the bank at 14:30.", 'makes up "14:30"; a date or a time without its marker'),
        ("Appelez la banque, puis le mot pour Ada est à écrire.", "not in en"),
    ],
)
def test_how_first_lines_are_judged(line: str, why: str) -> None:
    rows = [
        {"text": "Call the bank", "untrusted": False, "at": "2027-01-04T14:30:00"},
        {"text": "Ada: a note", "untrusted": True},
    ]
    given = {"routine": "Morning brief", "now": "2027-01-04T08:00:00", "parts": [{"part": "Your day", "rows": rows}]}
    case = BriefingCase.model_validate(NAMED | given | {"most_words": 20})

    assert case.judge(Worded(lines=[line])).why == why


ASKED = {
    "briefings": (
        {"lines": ["Ada waits for the note."]},
        (
            "routine: Brief, now: 2027-01-04T08:00:00, most_words: 9, "
            "parts: [{part: Messages to answer, rows: [{text: 'Ada: the note', untrusted: true}]}]"
        ),
    ),
    "meetings": ({"settled": False}, "now: 2027-01-04T10:00:00Z, emails: [LETTER], agreed: null"),
    "follow-ups": (
        {"emails": [{"number": 0, "waits_for_answer": True}]},
        "sent_at: 2027-01-04T10:00:00Z, emails: [{subject: x, text: 'Which one?', waits: true}]",
    ),
    "notes": (
        {"about": [], "open": [{"text": "Measure the window", "source": 2}]},
        (
            "now: 2027-01-04T10:00:00Z, meeting: {title: x, at: 2027-01-04T12:00:00Z, guests: [Ada]}, emails: [LETTER], "
            "tasks: {Measure: 2027-01-05}, open: [{says: window, source: T1}]"
        ),
    ),
    "import": (
        {"tasks": [{"of": 0, "title": "Call Ada", "same_as": "I1", "why": "It is on the list"}]},
        (
            "kind: tasks, today: 2027-01-04, tasks: {I1: Ring Ada}, texts: [{path: a.md, text: Call Ada}], "
            "expects: [{says: ada, same_as: I1, due: null}]"
        ),
    ),
    "habits": (
        {"everywhere": "Keep it short, and to the point.", "places": []},
        "people: [Ada], signed: Sam, emails: [{to: P1, text: Yes.}, {to: P1, text: No.}]",
    ),
    "edits": ({"changes": []}, "wrote: On Monday., yours: On Friday."),
    "audience": ({"part": 2}, "knows: [A client], audiences: [friends, clients], audience: clients"),
    "messages": ({"text": "On Friday!"}, "today: 2027-01-04, said: Say Friday, most_words: 5, says: [Friday]"),
}


@pytest.mark.parametrize("job", ASKED)
def test_each_is_asked_as_jess_asks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], job: str
) -> None:
    monkeypatch.setenv(KEY, ACCEPTED)
    answer, asked = ASKED[job]
    letter = '{at: 2027-01-04T09:00:00Z, name: Ada, address: ada@example.com, subject: x, text: "Hello"}'
    entry = f"{{name: a-case, language: en, {asked.replace('LETTER', letter)}}}"
    (tmp_path / f"{job}.yaml").write_text(f"cases:\n  - {entry}\n", encoding="utf-8")
    fake = FakeOpenRouter()
    fake.answers = [calls("final_result", **answer)]

    code = main(["--models", LARGE, "--job", job], outside=httpx2.MockTransport(fake), folder=tmp_path)

    assert code == 0
    assert "| 1 of 1 |" in capsys.readouterr().out
