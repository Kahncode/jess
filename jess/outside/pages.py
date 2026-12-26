"""
A page of the brain as the model that answers from it reads it (features §16, tech §1.3), each fact with a name.

It is the page's text, without its file header. A run that reads a page any other way gets a `PageRead`, through the gate.

What someone else claims in its facts, and whose claim it is, is their words: checked for orders and marked, like any
text from outside. When the page holds more of theirs, as its name, that of a page it links to or a claim elsewhere, all
of it is.
"""

from collections.abc import Callable
from dataclasses import dataclass

from jess.commands.brain.known import UNMARKED, Confidence, Fact, Known
from jess.commands.brain.loaded import Pages, holds_claim
from jess.commands.brain.page import Page
from jess.commands.brain.paths import SUFFIX
from jess.commands.decisions.beside import FoundIn
from jess.commands.injection.checked import Verdict
from jess.outside.gate import Gate


@dataclass(frozen=True)
class ToldPage:
    path: str
    text: str
    # Some words were held back, or couldn't be checked: they aren't in the text
    left_out: bool


async def tell_page(gate: Gate, pages: Pages, path: str, label: Callable[[Fact], str]) -> ToldPage:
    """`label`: what comes before a fact, to name it by. No transaction is open meanwhile: the gate may call a model."""
    page = Page.of(pages.page(path).content().decode("utf-8", errors="replace"))
    facts: dict[str, Fact] = {}
    for fact in page.facts:
        # One said twice is as sure as its surest line
        key = fact.text.casefold()
        if key not in facts or fact.known.confidence.strength > facts[key].known.confidence.strength:
            facts[key] = fact
    claims = {key: _claim(fact) for key, fact in facts.items() if fact.known.confidence is Confidence.CLAIMED}
    whole = pages.names_outside(path) or holds_claim(_without(page, facts))
    # Whole, the same texts as those of a `PageRead`, so they are checked once
    words = [path, page.text] if whole else list(claims.values())
    thing = FoundIn(place="page", name=path.removesuffix(SUFFIX))
    verdict = (await gate.verdicts({thing: words}))[thing] if words else Verdict.CLEAR
    for key, fact in facts.items():
        known, said = fact.known, fact.text
        if key in claims and not whole:
            known, said = Known(Confidence.CLAIMED, on=fact.known.on), gate.say(claims[key], verdict)
        page = page.correcting(fact.text, Fact(f"{label(fact)}{said}", known)) or page
    text = "".join(page.lines[page.body :]).strip()
    if whole:
        path, text = gate.say(path, verdict), gate.say(text, verdict)
    return ToldPage(path, text, left_out=verdict is not Verdict.CLEAR)


def _without(page: Page, facts: dict[str, Fact]) -> Page:
    """The rest of the page, its facts' lines taken for yours."""
    for fact in facts.values():
        page = page.correcting(fact.text, Fact(fact.text, UNMARKED)) or page
    return page


def _claim(fact: Fact) -> str:
    return f"{fact.text} (says {fact.known.source or 'someone else'})"
