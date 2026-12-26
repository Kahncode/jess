"""
A page as a run reads it: its words, whose they are, and the projects and people it is about (tech §1.3, §1.5).

A page that holds a claim is someone else's words, whole. So is one whose name a tainted run wrote, and one that names
such a page in a link.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from functools import cached_property

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.known import Confidence, same_fact, split_fact
from jess.commands.brain.page import Page
from jess.commands.brain.paths import CORE_FACTS, PageKind, kind_of, resolve, same_name
from jess.commands.brain.read import PageNotFoundError
from jess.commands.brain.recorded import CORE_FACTS_CAP, brain_files, in_files
from jess.commands.injection.origins import outside_page_names
from jess.outside.markers import neutral


class LoadedPage(BaseModel):
    """What a run read some of: recorded in `run_sources`."""

    path: str
    untrusted: bool
    # Not for the model: for the check on what goes out
    projects: list[str] = Field(default=[], exclude=True)
    # And the companies
    people: list[str] = Field(default=[], exclude=True)


class LinkedPage(BaseModel):
    """A page that is only named."""

    path: str
    # Its name was written by a run that had read someone else's words
    untrusted: bool


class PageRead(LoadedPage):
    kind: PageKind
    # Whole. Each fact ends with how it is known
    text: str
    links: list[LinkedPage]
    linked_from: list[LinkedPage]
    # The most characters its text holds; None: no limit
    cap: int | None


@dataclass(frozen=True)
class Pages:
    """Every page there is, as it is now."""

    content: Mapping[str, bytes]
    # Those whose name may be someone else's words
    named_outside: frozenset[str]

    @cached_property
    def _parsed(self) -> dict[str, Page]:
        return {path: Page.read(content) for path, content in self.content.items()}

    def page(self, path: str) -> Page:
        """Empty for the core facts not written yet."""
        return self._parsed.get(path) or Page.of("")

    def find(self, wanted: str) -> str:
        """The page a model names, by its path or its name, as it was shown. `PageNotFoundError`: none."""
        if wanted in self.content or wanted == CORE_FACTS:
            return wanted
        if (path := resolve(wanted, "", self.content)) is not None:
            return path
        # Marked words are shown in their plain form (`jess.outside.markers`)
        shown = same_name(neutral(wanted))
        for path in self.content:
            if same_name(neutral(path)) == shown:
                return path
        raise PageNotFoundError

    def fact(self, path: str, wanted: str) -> str | None:
        """The text of the fact a model names, with or without how it is known. None: the page has no such fact."""
        said = neutral(split_fact(wanted.removeprefix("- "))[0])
        texts = [fact.text for fact in self.page(path).facts]
        return next((text for text in texts if same_fact(neutral(text), said)), None)

    def named(self, path: str) -> LinkedPage:
        return LinkedPage(path=path, untrusted=path in self.named_outside)

    def _linked(self, path: str) -> list[str]:
        found = (resolve(link, path, self.content) for link in self.page(path).links)
        return list(dict.fromkeys(each for each in found if each is not None and each != path))

    def names_outside(self, path: str) -> bool:
        """Whether its name, or that of a page it links to, may be someone else's words."""
        return not self.named_outside.isdisjoint([path, *self._linked(path)])

    def loaded(self, path: str) -> LoadedPage:
        linked = self._linked(path)
        about = [path, *linked]
        return LoadedPage(
            path=path,
            untrusted=holds_claim(self.page(path)) or self.names_outside(path),
            projects=[each for each in about if kind_of(each) is PageKind.PROJECT],
            people=[each for each in about if kind_of(each) in {PageKind.PERSON, PageKind.COMPANY}],
        )

    def read(self, path: str) -> PageRead:
        return PageRead(
            **dict(self.loaded(path)),
            kind=kind_of(path),
            text=self.page(path).text.encode("utf-8", "surrogateescape").decode("utf-8", "replace"),
            links=[self.named(each) for each in self._linked(path)],
            linked_from=[self.named(each) for each in self.content if each != path and path in self._linked(each)],
            cap=CORE_FACTS_CAP if path == CORE_FACTS else None,
        )


def holds_claim(page: Page) -> bool:
    """Whether a line, wherever it is, says that someone else claims it: their words are in the page."""
    known = (split_fact(line)[1] for line in page.lines)
    return any(each is not None and each.confidence is Confidence.CLAIMED for each in known)


async def pages_now(session: AsyncSession) -> Pages:
    content = await in_files(brain_files(session).pages)
    return Pages(content, frozenset(await outside_page_names(session)))
