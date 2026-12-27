"""Cutting a text in passages (tech §2.9): short enough to quote whole, and long enough to say what they are about."""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass

# About 250 words
PASSAGE_LENGTH = 1_500
# A cut is looked for in the last part of a passage: a paragraph's end first, then a line's, a sentence's, a word's
_SEARCHED = PASSAGE_LENGTH // 2
_ENDS = ("\n\n", "\n", ". ", " ")
_BETWEEN = "\n\n"


@dataclass(frozen=True)
class Passage:
    """`start` and `end`: the characters it spans in the whole text, its parts one after the other."""

    label: str
    start: int
    end: int
    text: str


def passages(parts: Sequence[tuple[str, str]]) -> list[Passage]:
    """`parts`: each with where it is, "Page 3", and its text. A passage never holds words of two parts."""
    found: list[Passage] = []
    at = 0
    for label, text in parts:
        found += [
            Passage(label, at + start, at + end, text[start:end])
            for start, end in _spans(text)
            if text[start:end].strip()
        ]
        at += len(text) + len(_BETWEEN)
    return found


def _spans(text: str) -> Iterator[tuple[int, int]]:
    start = 0
    while len(text) - start > PASSAGE_LENGTH:
        end = _cut(text, start)
        yield start, end
        start = end
    yield start, len(text)


def _cut(text: str, start: int) -> int:
    last = start + PASSAGE_LENGTH
    for ending in _ENDS:
        if (found := text.rfind(ending, last - _SEARCHED, last)) != -1:
            return found + len(ending)
    return last
