"""
A fact's line (features §16): plain text, ending with how Jess knows it, between parentheses.

- `(you said, 2026-11-03)`: the user said it, or wrote the line.
- `(worked out, 4 invoices, 2026-11-03)`: Jess inferred it, from what is named.
- `(claimed by an email from Marta, 2026-12-10)`: someone else says so, in a named source.

The date may be missing, and so may what it was worked out from. A line with no such ending was written by hand: the
user said it.
"""

import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from enum import StrEnum


class Confidence(StrEnum):
    STATED = "stated"
    INFERRED = "inferred"
    CLAIMED = "claimed"

    @property
    def strength(self) -> int:
        return (Confidence.CLAIMED, Confidence.INFERRED, Confidence.STATED).index(self)


_SAID = {"you said": Confidence.STATED, "worked out": Confidence.INFERRED, "claimed by": Confidence.CLAIMED}
_WORDS = {confidence: words for words, confidence in _SAID.items()}
# The last parentheses of the line alone: nothing written in a fact's text passes for its ending
_ENDING = re.compile(
    r"\((?P<said>you said|worked out|claimed by)(?P<source>[^()]*?)(?:, (?P<on>\d{4}-\d{2}-\d{2}))?\)\s*$"
)


def one_line(text: str) -> str:
    """The text on one line, with no control character: what a fact holds can never become a line of its own."""
    return " ".join("".join(" " if unicodedata.category(c) in {"Cc", "Zl", "Zp"} else c for c in text).split())


@dataclass(frozen=True)
class Known:
    """How Jess knows a fact, and since when. `source`: whose claim it is, or what it was worked out from."""

    confidence: Confidence
    source: str | None = None
    on: date | None = None

    def __str__(self) -> str:
        said = _WORDS[self.confidence]
        # Parentheses end the note, so a source has none
        source = one_line(re.sub(r"[()]", " ", self.source or ""))
        if self.confidence is Confidence.CLAIMED:
            said += f" {source or 'someone else'}"
        elif self.confidence is Confidence.INFERRED and source:
            said += f", {source}"
        return f"({said}{f', {self.on.isoformat()}' if self.on else ''})"


UNMARKED = Known(Confidence.STATED)


@dataclass(frozen=True)
class Fact:
    text: str
    known: Known


def split_fact(line: str) -> tuple[str, Known | None]:
    """The fact's text and how Jess knows it: None when the line doesn't say."""
    found = _ENDING.search(line)
    if found is None:
        return one_line(line), None
    confidence, source = _SAID[found["said"]], found["source"]
    if confidence is Confidence.CLAIMED:
        named = source.startswith(" ") and source.strip()
    else:
        named = not source or (source.startswith(", ") and confidence is Confidence.INFERRED)
    if not named:
        return one_line(line), None
    try:
        on = date.fromisoformat(found["on"]) if found["on"] else None
    except ValueError:
        return one_line(line), None
    return one_line(line[: found.start()]), Known(confidence, source.strip(" ,") or None, on)


def same_fact(one: str, other: str) -> bool:
    return one_line(one).casefold() == one_line(other).casefold()
