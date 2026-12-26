"""
A page of the brain as a model may read it (features §16, tech §1.3): its text, without its file header.

What someone else claims there, and whose claim it is, is their words: checked for orders and marked, like any text
from outside. Every other line is yours or Jess's.
"""

from collections.abc import Callable
from dataclasses import dataclass

from jess.commands.brain.known import Confidence, Fact, Known
from jess.commands.brain.page import Page
from jess.commands.brain.paths import name_of
from jess.commands.decisions.beside import FoundIn
from jess.commands.injection.checked import Verdict
from jess.outside.gate import Gate


@dataclass(frozen=True)
class ToldPage:
    text: str
    # Someone else's words are in it, held back or not
    untrusted: bool
    # Some were held back, or couldn't be checked: they aren't in the text
    left_out: bool


async def tell_page(gate: Gate, path: str, page: Page, label: Callable[[Fact], str] = lambda _: "") -> ToldPage:
    """`label`: what comes before a fact, to name it by. No transaction is open meanwhile: the gate may call a model."""
    page = Page.of(page.content().decode("utf-8", errors="replace"))
    facts: dict[str, Fact] = {}
    for fact in page.facts:
        # One said twice is as sure as its surest line
        key = fact.text.casefold()
        if key not in facts or fact.known.confidence.strength > facts[key].known.confidence.strength:
            facts[key] = fact
    claims = {key: _claim(fact) for key, fact in facts.items() if fact.known.confidence is Confidence.CLAIMED}
    thing = FoundIn(place="page", name=name_of(path))
    verdict = (await gate.verdicts({thing: list(claims.values())}))[thing] if claims else Verdict.CLEAR
    for key, fact in facts.items():
        known = Known(Confidence.CLAIMED, on=fact.known.on) if key in claims else fact.known
        said = gate.say(claims[key], verdict) if key in claims else fact.text
        page = page.correcting(fact.text, Fact(f"{label(fact)}{said}", known)) or page
    text = "".join(page.lines[page.body :]).strip()
    return ToldPage(text, untrusted=bool(claims), left_out=verdict is not Verdict.CLEAR)


def _claim(fact: Fact) -> str:
    return f"{fact.text} (says {fact.known.source or 'someone else'})"
