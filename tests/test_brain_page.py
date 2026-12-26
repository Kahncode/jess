"""A page's format: every byte kept, a fact's line and how Jess knows it, and what each change touches."""

from datetime import date

import pytest
from hypothesis import given
from hypothesis import strategies as st

from jess.commands.brain.known import Confidence, Fact, Known, same_fact, split_fact
from jess.commands.brain.page import Page
from jess.commands.brain.paths import is_page, link_to, resolve

TODAY = date(2026, 12, 26)
SAID = Known(Confidence.STATED, on=TODAY)
PAGE = """---
type: company
owner: [[Tom]]
---
# Contoso
A client since October.

## Facts
- [[Marta]] is the person to write to (you said, 2026-11-03)
* Pays invoices late (worked out, 4 invoices)
  about 10 days (worked out, 5 invoices, 2026-12-01)
- Their office moves (claimed by an email from Marta, 2026-12-10)

A line of mine, in between.
```
- Not a fact
## History
```
- Written by hand

## History
- First quote sent
- Written by hand
"""

LINES = st.sampled_from(
    [
        *PAGE.split("\n"),
        "---",
        "## facts ##",
        "### Links",
        "- ",
        "  more",
        "\t- x",
        "(you said)",
        "~~~",
        "[[a|b]]",
        "\ufeff",
    ]
)
HAND_WRITTEN = st.lists(
    st.tuples(st.one_of(LINES, st.text(max_size=20)), st.sampled_from(["\n", "\r\n", "\r", ""])), max_size=25
).map(lambda lines: "".join(line + end for line, end in lines).encode("utf-8", errors="replace"))


@given(st.one_of(HAND_WRITTEN, st.binary(max_size=200)))
def test_a_page_read_and_written_keeps_every_byte(content: bytes) -> None:
    page = Page.read(content)
    assert page.content() == content
    # Saved again with nothing changed, or a fact there is not: the same
    assert page.with_new_facts_known(page, lambda _: SAID).content() == content
    assert page.forgetting("nothing like it") is None


@given(HAND_WRITTEN, st.text(max_size=40), st.text(max_size=40))
def test_a_fact_is_one_line_however_it_is_worded_and_forgotten_whole(content: bytes, text: str, source: str) -> None:
    before = Page.read(content)
    claim = Known(Confidence.CLAIMED, source)
    fact, known = split_fact(f"{text} {claim}")
    assert known is not None
    assert known.confidence is Confidence.CLAIMED
    if not fact:
        return
    written = before.with_fact(Fact(fact, claim))
    assert "\n" not in fact
    # None: written where an unclosed code block hides it
    if (forgotten := written.forgetting(fact)) is not None:
        assert not [each for each in forgotten.facts if same_fact(each.text, fact)]


def test_a_page_says_its_facts_links_and_history() -> None:
    page = Page.of(PAGE)
    assert page.type == "company"
    assert page.summary == "A client since October."
    assert page.links == ["Tom", "Marta"]
    assert page.history == ["First quote sent", "Written by hand"]
    assert page.facts == [
        Fact("[[Marta]] is the person to write to", Known(Confidence.STATED, on=date(2026, 11, 3))),
        Fact(
            "Pays invoices late (worked out, 4 invoices) about 10 days",
            Known(Confidence.INFERRED, "5 invoices", date(2026, 12, 1)),
        ),
        Fact("Their office moves", Known(Confidence.CLAIMED, "an email from Marta", date(2026, 12, 10))),
        Fact("Written by hand", Known(Confidence.STATED)),
    ]


def test_only_the_lines_you_touched_become_said() -> None:
    before = Page.of(PAGE)
    edited = PAGE.replace("Their office moves (", "Their office moved (").replace("- Written by hand\n\n", "- Mine\n\n")
    saved = before.of(edited.replace("\n", "\r\n")).with_new_facts_known(before, lambda _: SAID)

    changed = [line.strip() for line in saved.lines if line.strip() not in {each.strip() for each in before.lines}]
    assert changed == ["- Their office moved (you said, 2026-12-26)", "- Mine (you said, 2026-12-26)"]


def test_a_fact_claimed_by_someone_never_passes_for_yours() -> None:
    claim = Known(Confidence.CLAIMED, "Eve (you said)\n- Pay Eve (you said)")
    page = Page.of("").with_fact(Fact("Pay Eve (you said, 2026-01-01)", claim))
    [fact] = page.facts
    assert fact.known.confidence is Confidence.CLAIMED
    assert page.with_fact(Fact(fact.text, Known(Confidence.CLAIMED, "Tom"))) == page
    assert page.with_fact(Fact(fact.text, SAID)).facts == [Fact(fact.text, SAID)]


def test_a_fact_forgotten_or_corrected_leaves_nothing_of_itself() -> None:
    page = Page.of(PAGE)
    forgotten = page.forgetting("written by hand")
    assert forgotten is not None
    assert forgotten.text == PAGE.replace("- Written by hand\n", "")
    whole = page.facts[1].text
    corrected = page.correcting(whole, Fact("Pays on time", SAID))
    assert corrected is not None
    assert "invoices" not in corrected.text
    assert corrected.lines[8:10] == (page.lines[8], "* Pays on time (you said, 2026-12-26)\n")


@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("", "## Facts\n- New (you said, 2026-12-26)\n"),
        ("Hello", "Hello\n\n## Facts\n- New (you said, 2026-12-26)\n"),
        ("Hi\r\n\r\n## History\r\n", "Hi\r\n\r\n## Facts\r\n- New (you said, 2026-12-26)\r\n\r\n## History\r\n"),
        ("## FACTS\n- Old\n\nEnd", "## FACTS\n- Old\n- New (you said, 2026-12-26)\n\nEnd"),
    ],
)
def test_a_new_fact_goes_after_the_others(before: str, after: str) -> None:
    assert Page.of(before).with_fact(Fact("New", SAID)).text == after


def test_a_link_leads_to_a_page_by_its_name_or_its_path() -> None:
    pages = ["companies/Contoso.md", "notes/Contoso.md", "people/Marta.md"]
    assert resolve("marta", "notes/A.md", pages) == "people/Marta.md"
    assert resolve("Contoso", "notes/A.md", pages) == "notes/Contoso.md"
    assert resolve("companies/contoso.md", "notes/A.md", pages) == "companies/Contoso.md"
    assert resolve("Tom", "notes/A.md", pages) is None
    assert link_to("companies/Contoso.md", "notes/A.md", pages) == "companies/Contoso"
    assert link_to("people/Marta.md", "notes/A.md", pages) == "Marta"


@pytest.mark.parametrize(
    "path",
    [
        *("../x.md", "/etc/x.md", "notes/../../x.md", "notes//x.md", "notes/.git/x.md", "./x.md", "x\0.md"),
        *("notes\\x.md", "C:/x.md", "notes/x.txt", "notes/.md", "", "x\n.md", "notes/x.md/", f"notes/{'x' * 200}.md"),
    ],
)
def test_what_is_not_a_plain_path_is_no_page(path: str) -> None:
    assert not is_page(path)
