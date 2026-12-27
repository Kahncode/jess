"""
The places of topics in a text (features §5b): code cuts it in numbered sentences, and finds each excerpt in them.

An excerpt that isn't in the text drops its topic: a model may have made it up. Then the passages are cut again, so
that none holds words of two topics, but for a sentence that is about both.
"""

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

_LINE = re.compile(r"[^\n]*\n+|[^\n]+$")
_SENTENCE = re.compile(r".+?(?:[.!?…]+[\"'»”)]*\s+|$)", re.DOTALL)
# A shorter excerpt would be found anywhere
_LEAST = 6
# One sign for one, so that a place in one is the same in the other
_SAME = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u2013": "-", "\u2014": "-"})


@dataclass(frozen=True)
class Span:
    start: int
    end: int


@dataclass(frozen=True)
class Place:
    """Where a topic is: its sentences, by their numbers, and the source's own words that show it."""

    first: int
    last: int
    excerpt: str
    # The sentence the excerpt begins in
    at: int


def sentences(text: str) -> list[Span]:
    """All of the text, one after the other."""
    found = []
    for line in _LINE.finditer(text):
        for each in _SENTENCE.finditer(line.group()):
            if each.group().strip() or not found:
                found.append(Span(line.start() + each.start(), line.start() + each.end()))
            else:
                # Blank: with the one before
                found[-1] = Span(found[-1].start, line.start() + each.end())
    return found


def find(units: Sequence[str], first: int, last: int, excerpt: str) -> Place | None:
    """
    The place of a topic said to be from one number to another. None: its excerpt isn't in the text.

    The excerpt decides: in other sentences than those, it is these the topic is in.
    """
    words = excerpt.translate(_SAME).split()
    if len(" ".join(words)) < _LEAST:
        return None
    wanted = re.compile(r"\s+".join(map(re.escape, words)), re.IGNORECASE)
    starts, whole = [], ""
    for each in units:
        starts.append(len(whole))
        whole += each if each[-1:].isspace() else f"{each}\n"
    plain = whole.translate(_SAME)
    found = [each.span() for each in wanted.finditer(plain)]
    if not found:
        return None

    def numbers(span: tuple[int, int]) -> tuple[int, int]:
        begins = max(at for at, start in enumerate(starts) if start <= span[0])
        return begins, max(at for at, start in enumerate(starts) if start < span[1])

    said = range(first, last + 1)
    within = [(span, on) for span in found if (on := numbers(span))[0] in said and on[1] in said]
    span, (begins, ends) = within[0] if within else (found[0], numbers(found[0]))
    quoted = " ".join(whole[slice(*span)].split())
    return Place(first, last, quoted, begins) if within else Place(begins, ends, quoted, begins)


@dataclass(frozen=True)
class Piece:
    """Some sentences of one passage that are about the same topics, by their numbers."""

    # Those of the sentences, in the passage's own list
    first: int
    last: int
    topics: frozenset[int]


def pieces(numbers: Sequence[int], places: Iterable[tuple[int, Place]]) -> list[Piece]:
    """`numbers`: those of the passage's sentences. `places`: each topic's, by its number."""
    known = list(places)
    found: list[Piece] = []
    for number in numbers:
        about = frozenset(topic for topic, place in known if place.first <= number <= place.last)
        if found and found[-1].topics == about:
            found[-1] = Piece(found[-1].first, number, about)
        else:
            found.append(Piece(number, number, about))
    return found
