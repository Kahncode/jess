"""The brain as the app reads it: its folders, a page with its facts typed and its links both ways, and its history."""

from collections import defaultdict, deque
from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel

from jess.commands.brain.files import BrainFiles, version_of
from jess.commands.brain.known import Confidence
from jess.commands.brain.page import Page
from jess.commands.brain.paths import CORE_FACTS, FOLDERS, PageKind, folder_of, kind_of, name_of, resolve
from jess.commands.brain.recorded import CORE_FACTS_CAP
from jess.commands.layer import NotFoundError
from jess.data_repo import Area

_HISTORY_LIMIT = 200


class PageNotFoundError(NotFoundError):
    code = "page_not_found"

    def __init__(self) -> None:
        super().__init__("There is no such page in the brain")


class PageName(BaseModel):
    # In the brain's folder, and what names it everywhere: "companies/Contoso.md"
    path: str
    name: str
    kind: PageKind


class FolderView(BaseModel):
    # "companies"; "" for pages at the top, beside the core facts
    path: str
    # The kind of its pages
    kind: PageKind
    count: int
    pages: list[PageName]


class BrainView(BaseModel):
    # The core facts page, at the top. It may not be written yet
    core_facts: str = CORE_FACTS
    folders: list[FolderView]


class FactView(BaseModel):
    text: str
    confidence: Confidence
    # Whose claim it is, or what it was worked out from
    source: str | None
    on: date | None


class ConflictView(BaseModel):
    """Two facts that contradict each other, until you say which is right."""

    id: UUID
    # Two, in the page's order
    facts: list[FactView]


class PageLink(BaseModel):
    # As the page writes it
    name: str
    # None: no page has that name yet
    path: str | None


class PageView(PageName):
    # The whole file, which a save gives back changed, with its version
    text: str
    # What a save must start from. None: the core facts page before its first line
    version: str | None
    summary: str
    facts: list[FactView]
    # Those Jess asks about, at the page's top
    conflicts: list[ConflictView]
    history: list[str]
    links: list[PageLink]
    linked_from: list[PageName]
    # The most characters its text holds; None: no limit of its own
    cap: int | None


class PageCommit(BaseModel):
    """One change of the page's file, as the data repository keeps it."""

    id: str
    at: datetime
    summary: str


def named(path: str) -> PageName:
    return PageName(path=path, name=name_of(path), kind=kind_of(path))


def _shown(text: str) -> str:
    """As the API can send it: bytes that aren't UTF-8 are shown as `�`."""
    return text.encode("utf-8", errors="surrogateescape").decode("utf-8", errors="replace")


def given_back(text: str, before: Page) -> Page:
    """
    The page a save gives back, started from `before` as it was shown.

    A line left as it was shown is the line `before` has, with its bytes that aren't UTF-8.
    """
    were: defaultdict[str, deque[str]] = defaultdict(deque)
    for line in before.lines:
        were[_shown(line).rstrip()].append(line.rstrip())
    lines: list[str] = []
    for line in Page.of(text).lines:
        said = line.rstrip()
        same = were.get(said)
        lines.append((same.popleft() if same else said) + line[len(said) :])
    return Page(tuple(lines))


def read_brain(files: BrainFiles) -> BrainView:
    folders: dict[str, list[PageName]] = {folder: [] for folder in FOLDERS.values()}
    for path in files.pages():
        if path != CORE_FACTS:
            folders.setdefault(folder_of(path), []).append(named(path))
    return BrainView(
        folders=[
            FolderView(path=folder, kind=kind_of(f"{folder}/"), count=len(pages), pages=pages)
            for folder, pages in folders.items()
        ]
    )


def read_page(files: BrainFiles, path: str) -> PageView:
    content = files.read(path)
    if content is None and path != CORE_FACTS:
        raise PageNotFoundError
    page, pages = Page.read(content or b""), files.pages()
    others = {other: Page.read(text).links for other, text in pages.items() if other != path}
    return PageView(
        **named(path).model_dump(),
        text=_shown(page.text),
        version=version_of(content),
        summary=_shown(page.summary),
        facts=[
            FactView(
                text=_shown(fact.text),
                confidence=fact.known.confidence,
                source=None if fact.known.source is None else _shown(fact.known.source),
                on=fact.known.on,
            )
            for fact in page.facts
        ],
        # Kept in the database (`jess.commands.brain.conflicts`)
        conflicts=[],
        history=[_shown(line) for line in page.history],
        links=[PageLink(name=_shown(link), path=resolve(link, path, pages)) for link in page.links],
        linked_from=[
            named(other)
            for other, links in others.items()
            if any(resolve(link, other, pages) == path for link in links)
        ],
        cap=CORE_FACTS_CAP if path == CORE_FACTS else None,
    )


def read_history(files: BrainFiles, path: str) -> list[PageCommit]:
    """Newest first. A page that was deleted still has one."""
    files.read(path)  # refused as any other path that isn't a page's
    commits = files.repo.history(Area.BRAIN, path, _HISTORY_LIMIT)
    if not commits and path != CORE_FACTS:
        raise PageNotFoundError
    return [PageCommit(id=c.id, at=c.at, summary=c.summary.partition(": ")[2]) for c in commits]
