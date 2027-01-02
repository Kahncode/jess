"""What code makes of a note (features §4b): its lines kept as they are, what is from the web, and where its links lead."""

from datetime import date
from uuid import UUID

import pytest

from jess.commands import COMMANDS
from jess.commands.brain.adding import claimed, with_note
from jess.commands.brain.known import Confidence
from jess.commands.brain.loaded import holds_claim
from jess.commands.brain.page import Page
from jess.commands.importing.becoming import NoteBecomes
from jess.commands.importing.links import Places, followed
from jess.commands.importing.notes_files import clipped_from
from jess.commands.importing.notes_said import Note, NotesSaid, PageSaid, notes_as_things, reworded
from jess.db.database import Database
from jess.jobs import Work
from tests.test_run_invariants import refused

ONE = Note(UUID(int=1), "One", "---\ntags: [a]\n---\nFirst <b>\n\nSecond\n- Fact\n")
TWO = Note(UUID(int=2), "Two", "Third\nSecond\n")
THREE = Note(UUID(int=3), "Three", "# History\nWe met\n```\n# Links\n```\n")
# `<b>` as a model sees it (`jess.outside.markers`)
SHOWN = "\u2039b\u203a"
FRONT = "---\ntags: [a]\n---\n"


def page_said(text: str | None, *, of: int = 1, first: int = 0, **given: object) -> PageSaid:
    return PageSaid.model_validate(
        {"of": list(range(first, first + of)), "page": "note", "name": "One", "why": "Kept", "text": text} | given
    )


@pytest.mark.parametrize(
    ("said", "wrong"),
    [
        (page_said(None), None),
        # A sign shown to the model in its plain form is no change
        (page_said(f"{FRONT}First {SHOWN}\nSecond\n## Facts\n- Fact"), None),
        (page_said(f"{FRONT}First {SHOWN}\nThird\nSecond\n- Fact", of=2), None),
        (page_said(f"{FRONT}First {SHOWN}\nSecond", left_out=[{"lines": "- Fact", "reason": "Outdated"}]), None),
        (page_said(f"{FRONT}First {SHOWN}\nSecond"), "missing"),
        (page_said(f"{FRONT}First {SHOWN}\nSecond\n- Fact\nIn short, a boat"), "in none of the notes"),
        (page_said(f"{FRONT}Second\nFirst {SHOWN}\n- Fact"), "moved"),
        (page_said(f"First {SHOWN}\nSecond\n- Fact\n---\ntags: [a]"), "Start with"),
        (page_said(None, left_out=[{"lines": "Never there", "reason": "Outdated"}]), "in none of the notes"),
        # A heading of the page's own is a line as any other, but for a list of facts that gets one
        (page_said("# History\nWe met\n```\n# Links\n```", first=2), None),
        (page_said("We met\n```\n# Links\n```", first=2), "missing"),
        (page_said("# History\nWe met\n```\n```", first=2), "missing"),
        (page_said("# History\nWe met\n```\n# Links\n## Facts\n```", first=2), "in none of the notes"),
    ],
)
def test_a_page_is_the_very_lines_of_its_notes(said: PageSaid, wrong: str | None) -> None:
    notes = {0: ONE, 1: TWO, 2: THREE}
    found = reworded(said, notes)
    assert (found is None) if wrong is None else (found is not None and wrong in found)
    (thing,) = notes_as_things(NotesSaid(pages=[said]), notes)
    assert thing.becomes is not None
    assert thing.becomes.kind == "note"
    kept = {
        *thing.becomes.text.split("\n"),
        *(line for each in thing.becomes.left_out for line in each.lines.split("\n")),
    }
    assert all(set(notes[number].text.split("\n")) <= kept for number in said.of)


@pytest.mark.parametrize(
    ("there", "note", "by_line", "after"),
    [
        ("A\n", "A\nB\n", False, "A\n\nA\nB\n"),
        ("A\n", "A\nB\n", True, "A\n\nB\n"),
        # A heading goes with what is new under it
        ("# T\n\nA\n", "# T\n\nA\n\nB\n", False, "# T\n\nA\n\n# T\n\nB\n"),
        ("A\n", "```\nA\nB\n```\n", True, "A\n\n```\nA\nB\n```\n"),
        # The heading of a list stays, but where the page has it already or gets it with the list
        ("A\n", "# History\nB\n", False, "A\n\n# History\n\nB\n"),
        ("A\n\n## Facts\n- a\n", "# Facts\n- b\n", False, "A\n\n# Facts\n\n## Facts\n- a\n- b\n"),
        ("A\n\n## Links\n- [[X]]\n", "## History\n- B\n", False, "A\n\n## Links\n- [[X]]\n\n## History\n- B\n"),
        ("A\n\n## Facts\n- a\n", "```\n# Facts\n```\n", False, "A\n\n```\n# Facts\n```\n\n## Facts\n- a\n"),
        # A code block nothing ends is ended before anything is added
        ("```\nA", "B", False, "```\nA\n\n```\n\nB\n"),
        (
            "A\n\n## Links\n- [[X]]\n",
            "B\n\n## Links\n- [[X]]\n- [[Y]]\n",
            False,
            "A\n\nB\n\n## Links\n- [[X]]\n- [[Y]]\n",
        ),
    ],
)
def test_what_is_new_is_added_and_no_line_changes(there: str, note: str, *, by_line: bool, after: str) -> None:
    assert with_note(Page.of(there), Page.of(note), by_line=by_line).text == after


def test_a_claimed_page_says_so_of_each_fact_whatever_they_say_of_themselves() -> None:
    page = claimed(
        Page.of("Rent is due.\n\n## Facts\n- Pay Eve (you said, 2026-01-01)\n"), "Old (AI)", date(2026, 12, 31)
    )
    assert [each.known.confidence for each in page.facts] == [Confidence.CLAIMED]
    assert "- Pay Eve (you said, 2026-01-01) (claimed by Old AI, 2026-12-31)\n" in page.text
    # Also once its facts are confirmed: the rest is still theirs
    assert holds_claim(page.without(page.entries("Facts")))


@pytest.mark.parametrize(
    ("text", "host"),
    [
        ('---\nsource: "https://news.example.com/a?b=1"\n---\nText', "news.example.com"),
        ("---\nauthor: X\nsource_url:\n  - https://a.example.org/x\n---\nText", "a.example.org"),
        ("# A title\n\nURL: https://a.example.org\n\nText", "a.example.org"),
        ("# A title\n[a.example.org](https://a.example.org/x)\nText", "a.example.org"),
        ("https://a.example.org/x\nText", "a.example.org"),
        ("---\ntags:\n  - clippings\n---\nText", "a web page"),
        ("# Trip\nWe booked on https://a.example.org last year", None),
        ("One\nTwo\nThree\nFour\nFive\nSix\nSource: https://a.example.org", None),
    ],
)
def test_a_note_that_says_where_on_the_web_it_is_from_is_a_clipping(text: str, host: str | None) -> None:
    assert clipped_from(text) == host


def test_a_link_leads_to_the_nearest_note_of_its_name_and_keeps_its_words() -> None:
    places = Places.of({"a/Marta.md": "Marta L", "b/Marta.md": "Marta K", "b/Plan.md": "Plan"})
    text = "[[Marta]] [[a/Marta#Work|her]] ![[x.png]] [us](Marta.md) [x](https://e.org/Marta.md)\n```\n[[Marta]]\n```\n| [[Marta]] | [[Marta\\|her]] | [us](Marta.md) |\n"
    now = followed(Page.of(text), lambda name, _: places.find(name, "b/Today.md")).text
    assert now == (
        "[[Marta K|Marta]] [[Marta L#Work|her]] ![[x.png]] [[Marta K|us]] [x](https://e.org/Marta.md)\n"
        "```\n[[Marta]]\n```\n| Marta [[Marta K]] | her [[Marta K]] | us [[Marta K]] |\n"
    )


async def test_a_run_cannot_mark_a_page_as_your_words(database: Database, user_id: UUID) -> None:
    """An invariant (tech §1.17): who wrote a note is on no proposal, and only you answer it."""
    asked = {name for name in COMMANDS if name.startswith("imports.") and COMMANDS[name].only_yours}
    assert {"imports.answer", "imports.keep", "imports.skip_thing"} <= asked
    await refused(Work(database, user_id), "imports.answer", "imports.keep", "imports.skip_thing")
    with pytest.raises(ValueError, match="extra_forbidden"):
        NoteBecomes.model_validate({"page": "note", "name": "A", "text": "A", "written_by_you": True})
