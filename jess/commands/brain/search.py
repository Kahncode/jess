"""
Finding pages of the brain (features §16, tech §6.2): one function, for the app and for Jess.

GBrain ranks them, by their words and, with a model, by their meaning. The files are the record, so each of its results
is checked against them: its passage holds only text that is in the page now, which leaves out whatever GBrain wrote in
it, and a page that is gone is left out. A page that holds every word but isn't in its answer, as one it didn't read
yet, comes after. When GBrain doesn't answer, the words in the files find the pages alone, and the answer says so.
"""

import math
import re
import unicodedata
from collections.abc import Iterable, Mapping
from enum import StrEnum

from pydantic import BaseModel

from jess.commands.brain.files import BrainFiles
from jess.commands.brain.index import BrainIndex, IndexAnswer, IndexRow, IndexUnavailableError
from jess.commands.brain.page import Page
from jess.commands.brain.paths import SUFFIX
from jess.commands.brain.read import PageName, named
from jess.commands.brain.recorded import in_files

QUERY_MAX_LENGTH = 500
_WORD = re.compile(r"\w+")
# What Markdown starts a line with, which says nothing in a passage
_MARK = re.compile(r"^(?:#{1,6}|[-*+>])\s+")
# Shorter words match only whole: `on` isn't `one`
_BEGINS_FROM = 4


class SearchWay(StrEnum):
    """How the pages were found."""

    MEANING = "meaning"  # by GBrain, by their meaning and their words
    WORDS = "words"  # by GBrain, by their words: no model, or it didn't answer, as at the spending limit
    FILES = "files"  # by the words in the files: GBrain didn't answer


class FoundPage(PageName):
    # Of the page's own text
    passage: str
    # The higher, the better: to compare within one answer only
    score: float


class SearchView(BaseModel):
    way: SearchWay
    results: list[FoundPage]


async def search_brain(files: BrainFiles, index: BrainIndex, query: str, limit: int) -> SearchView:
    """The pages that answer the query, the best first, each once."""
    try:
        answer = await index.search(query, limit)
    except IndexUnavailableError:
        answer = None
    # Every page is read and looked through: in the thread, so the API goes on answering meanwhile
    return await in_files(lambda: _search_files(files, answer, query, limit))


def _search_files(files: BrainFiles, answer: IndexAnswer | None, query: str, limit: int) -> SearchView:
    """GBrain's answer checked against the files; without one, the words in the files alone. Blocking."""
    pages = {path: content.decode(errors="replace") for path, content in files.pages().items()}
    if answer is None:
        return SearchView(way=SearchWay.FILES, results=_by_words(query, pages)[:limit])
    found = _checked(answer.rows, pages)
    last = min((page.score for page in found), default=1.0)
    there = {page.path for page in found}
    missed = [
        page.model_copy(update={"score": min(page.score, last)})
        for page in _by_words(query, pages, every=True)
        if page.path not in there
    ]
    # They keep a place each time: GBrain fills its answer with pages that are only near
    room = max(limit - len(missed), math.ceil(limit / 2))
    way = SearchWay.MEANING if answer.by_meaning else SearchWay.WORDS
    return SearchView(way=way, results=[*found[:room], *missed][:limit])


def _checked(rows: Iterable[IndexRow], pages: Mapping[str, str]) -> list[FoundPage]:
    """Each page once, at its best row, with what of the passage is in the page."""
    by_key: dict[str, list[str]] = {}
    for path in pages:
        by_key.setdefault(_key(path.removesuffix(SUFFIX)), []).append(path)
    found: dict[str, FoundPage] = {}
    for row in rows:
        # Two names GBrain spells the same: the page that holds the passage
        for path in by_key.get(_key(row.slug), ()):
            passage = _in_page(row.chunk_text, pages[path])
            if passage and path not in found:
                found[path] = FoundPage(**named(path).model_dump(), passage=passage, score=row.score)
                break
    return list(found.values())


def _in_page(passage: str, text: str) -> str:
    """The lines of the passage that are in the page's text, wherever its lines break."""
    whole = " ".join(text.split())
    lines = (" ".join(line.split()) for line in passage.splitlines())
    return "\n".join(line for line in lines if line and line in whole)


def _plain(text: str) -> str:
    """Without case or accents."""
    split = unicodedata.normalize("NFD", text.casefold())
    return "".join(character for character in split if not unicodedata.combining(character))


def _key(path: str) -> str:
    """What a path and GBrain's spelling of it share: its letters and digits, folder by folder."""
    parts = ("".join(filter(str.isalnum, _plain(part))) for part in path.split("/"))
    return "/".join(part for part in parts if part)


def _by_words(query: str, pages: Mapping[str, str], *, every: bool = False) -> list[FoundPage]:
    """
    The pages that hold a word of the query, or `every` one, the best first.

    A word counts the more, the fewer pages hold it, so `the` hardly does.
    """
    wanted = set(_WORD.findall(_plain(query)))
    held = {path: _held(wanted, f"{path.removesuffix(SUFFIX)}\n{text}") for path, text in pages.items()}
    weights = {word: math.log(1 + len(pages) / (1 + sum(word in has for has in held.values()))) for word in wanted}
    total = sum(weights.values()) or 1.0
    found = [
        FoundPage(
            **named(path).model_dump(),
            passage=_best_line(pages[path], weights),
            score=round(sum(weights[word] for word in has) / total, 4),
        )
        for path, has in held.items()
        if has and (has == wanted or not every)
    ]
    return sorted(found, key=lambda page: (-page.score, page.path))


def _held(wanted: Iterable[str], text: str) -> set[str]:
    words = set(_WORD.findall(_plain(text)))
    return {
        word
        for word in wanted
        if word in words or (len(word) >= _BEGINS_FROM and any(each.startswith(word) for each in words))
    }


def _best_line(text: str, weights: Mapping[str, float]) -> str:
    """The line that holds the most of the query; for a page found by its name alone, its first that isn't a heading."""
    page = Page.of(text)
    lines = [line.strip() for line in page.lines[page.body :] if any(map(str.isalnum, line))]

    def holds(line: str) -> tuple[float, bool]:
        return sum(weights[word] for word in _held(weights, line)), not line.startswith("#")

    return _MARK.sub("", max(lines, key=holds, default=""))
