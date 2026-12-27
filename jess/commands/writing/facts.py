"""
What the page never holds (D145): it says how you write, never what about. Code refuses what it can tell.

- `private_in`: addresses, links, amounts, dates and long numbers, and the names given.
- `names_in`: the names in texts you wrote, which a run then may not repeat: people, companies, projects.
- `Letters.repeats`: a passage copied from one email.

A name can't always be told from a word. A line refused for nothing is written again otherwise, or left out.
"""

import re
from collections import Counter
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from functools import cached_property

from jess.commands.writing.languages import language_of

_ADDRESS = re.compile(r"\S+@\S+|\bhttps?://\S+|\bwww\.\S+", re.IGNORECASE)
_MONEY = r"(?:[$€£¥₹]|\b(?:USD|EUR|GBP|CHF|JPY|CAD|AUD|euros?|dollars?|pounds?|francs?)\b)"
_NUMBER = r"\d(?:[\d.,' \u00a0\u202f]*\d)?"
_AMOUNT = re.compile(rf"{_MONEY}\s?{_NUMBER}|{_NUMBER}\s?(?:k\b|m\b)?\s?{_MONEY}|{_NUMBER}\s?%", re.IGNORECASE)
_DATE = re.compile(r"\b\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}\b")
_LONG_NUMBER = re.compile(r"\d(?:[\s().,'\u2019+-]?\d){3,}")
_WORD = re.compile(r"[^\W\d_]+(?:['\u2019-][^\W\d_]+)*")
# "Marta's" and "Marta-style" hold a name as well as "Marta"
_INSIDE_A_WORD = re.compile(r"['\u2019-]")
_SENTENCE = re.compile(r"(?<=[.!?:;…])\s+|\n+")
# A greeting or a sign-off is shorter: its capitals are no names, but for those of whom you write to
_WORDS_OF_A_SENTENCE = 5
_SHORTEST_NAME = 3
_COPIED = 6
# Names of what a page may well be about
_NO_NAMES = frozenset(
    {"english", "french", "german", "spanish", "italian", "dutch", "portuguese", "whatsapp", "linkedin", "slack"}
    | {"gmail", "email", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"}
)


def words(text: str) -> list[str]:
    return _WORD.findall(text)


def _pieces(word: str) -> list[str]:
    return _INSIDE_A_WORD.split(word)


def _holds_a_name(word: str, names: Collection[str]) -> bool:
    return any(not each.islower() and each.casefold() in names for each in _pieces(word))


def private_in(text: str, names: Collection[str] = ()) -> list[str]:
    """What of it can't be on the page, as written. `names`: in lower case; one counts with its capital only."""
    found = [each[0].strip() for kind in (_ADDRESS, _AMOUNT, _DATE, _LONG_NUMBER) for each in kind.finditer(text)]
    found += [each for each in words(text) if _holds_a_name(each, names)]
    return list(dict.fromkeys(found))


def name_words(names: Iterable[str], own: Collection[str] = ()) -> set[str]:
    """Each word of the names, less those of yours, which you sign with."""
    every = {each.casefold() for name in names for word in words(name) for each in _pieces(word)}
    return {each for each in every if len(each) >= _SHORTEST_NAME} - set(own)


def names_in(texts: Iterable[str]) -> set[str]:
    """
    Words that have a capital inside a sentence, and are never written without: names, most likely.

    Not in German, where every noun has one: there, only the names given are known.
    """
    capital, small = set[str](), set[str]()
    for text in texts:
        small |= {each for word in words(text) for each in _pieces(word) if each.islower()}
        if language_of(text) == "de":
            continue
        for sentence in _SENTENCE.split(text):
            said = words(sentence)
            if len(said) >= _WORDS_OF_A_SENTENCE:
                capital |= {each.casefold() for word in said[1:] for each in _pieces(word) if each[0].isupper()}
    return {each for each in capital - small - _NO_NAMES if len(each) >= _SHORTEST_NAME}


@dataclass(frozen=True)
class Letters:
    """The texts a run read, and what of them it may not repeat."""

    texts: Sequence[str]
    # Of those they were sent to
    people: Collection[str]
    # The words of your own name
    own: Collection[str] = ()

    @cached_property
    def names(self) -> frozenset[str]:
        return frozenset(name_words(self.people, self.own) | (names_in(self.texts) - set(self.own)))

    @cached_property
    def _once(self) -> frozenset[tuple[str, ...]]:
        """The passages of a few words that one text alone has. One in several is a habit."""
        counted = Counter(each for text in self.texts for each in set(_passages(text)))
        return frozenset(each for each, times in counted.items() if times == 1)

    def repeats(self, text: str) -> list[str]:
        copied = [" ".join(each) for each in _passages(text) if each in self._once]
        return [*private_in(text, self.names), *copied[:1]]

    def without_private(self, text: str) -> str:
        """The lines that repeat nothing of them."""
        return "\n".join(line for line in text.splitlines() if not self.repeats(line)).strip()


def _passages(text: str) -> list[tuple[str, ...]]:
    said = [each.casefold() for each in words(text)]
    return [tuple(said[at : at + _COPIED]) for at in range(len(said) - _COPIED + 1)]
