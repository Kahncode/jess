"""
Confidentiality of the brain (features §18, tech §1.5): the pages a run had read, beside whom its text goes to.

A page may go to whom it is about, to the people of the same company, and to those of its projects. The page of a
person or a company is about them alone, whoever else it names; a note is about all it links to, so it goes only to
someone all of them are with. A project's people are those its page links to, and those whose own page links to it.

Who gets the text is told by the addresses you confirmed, never by a name or a claim. A link counts only on a page no
tainted run wrote in: someone else's words can't make a page theirs to read. The core facts are `core_sharing`'s.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.brain.files import BrainUnavailableError
from jess.commands.brain.loaded import Pages, pages_now
from jess.commands.brain.paths import CORE_FACTS, PageKind, kind_of, name_of
from jess.commands.effects.actions import Recipient
from jess.commands.effects.deciding import Wanted, register_check
from jess.commands.effects.saying import bold, listed
from jess.commands.effects.threads import linked_to
from jess.commands.effects.your_words import names
from jess.commands.injection.origins import outside_page_links
from jess.commands.people.views import Channel
from jess.db.brain_models import BrainPage
from jess.db.people_models import ContactAddress, Organisation, Person
from jess.db.run_models import RunSource


@dataclass(frozen=True)
class _Known:
    """Someone at an address you know: their page, if they have one, their company's, and the projects they are in."""

    name: str
    circle: frozenset[str]
    projects: frozenset[str]


@dataclass(frozen=True)
class _Reached:
    """A recipient. Several people may share an address: the text goes to all of them. None: nobody you know."""

    address: str
    known: tuple[_Known, ...]

    @property
    def names(self) -> list[str]:
        return [bold(each.name) for each in self.known] or [bold(self.address)]


class _Brain:
    def __init__(self, pages: Pages, doubtful: set[str], companies: dict[str, str]) -> None:
        self._pages, self._doubtful = pages, doubtful
        # Each person's company, by their pages
        self._companies = companies

    def circle(self, path: str) -> frozenset[str]:
        """The person or company, with the company they are of."""
        return frozenset(each for each in (path, self._companies.get(path)) if each)

    def projects_of(self, circle: frozenset[str]) -> frozenset[str]:
        trusted = [path for path in self._pages.content if path not in self._doubtful]
        named = {each for path in trusted if path in circle for each in self._pages.loaded(path).projects}
        projects = (path for path in trusted if kind_of(path) is PageKind.PROJECT)
        return frozenset(named | {path for path in projects if circle.intersection(self._pages.loaded(path).people)})

    def may_go(self, source: RunSource, to: _Known) -> bool:
        assert source.page is not None  # noqa: S101 - a page's source
        # Of those it links to, as it was when it was read
        linked = source.page not in self._doubtful
        about = [source.page] if _is_someone(source.page) else source.people if linked else []
        projects = source.projects if linked else [each for each in source.projects if each == source.page]
        in_project = not to.projects.isdisjoint(projects)
        return in_project or (bool(about) and all(self.circle(each) & to.circle for each in about))


def _is_someone(path: str) -> bool:
    return kind_of(path) in {PageKind.PERSON, PageKind.COMPANY}


@register_check
async def brain_pages(session: AsyncSession, wanted: Wanted) -> str | None:
    declared, run_id = wanted.declared, wanted.asker.run_id
    if declared.text is None or not declared.reaches_others or run_id is None:
        return None
    read = RunSource.page.is_not(None) & (RunSource.page != CORE_FACTS)
    query = select(RunSource).where(RunSource.run_id == run_id, read).order_by(RunSource.id)
    if not (sources := (await session.execute(query)).scalars().all()):
        return None
    brain = await _brain(session)
    reached = [await _reached(session, brain, each) for each in declared.recipients]
    if declared.person_id is not None:
        reached.append(await _person(session, brain, declared.person_id))
    linked = await linked_to(session, declared.thread)
    titles = [*linked.projects.values(), *([declared.changes.title] if declared.changes else [])]
    pages: list[str] = []
    whom: list[str] = []
    for source in sources:
        if _in_the_same(source, titles):
            continue
        others = [to for to in reached if not (to.known and all(brain.may_go(source, each) for each in to.known))]
        if others or not reached:
            pages.append(bold(name_of(source.page or "")))
            whom += [name for each in others for name in each.names]
    if not pages:
        return None
    to = listed(dict.fromkeys(whom)) if whom else "people I can't name"
    return f"The text uses {_said(pages)}, and this goes to {to}."


def _said(pages: Sequence[str]) -> str:
    named = dict.fromkeys(pages)
    return f"the {'page' if len(named) == 1 else 'pages'} {listed(named)}"


def _in_the_same(source: RunSource, titles: Sequence[str | None]) -> bool:
    """The event is part of this very project, by the title you gave it, or an item of it is linked to the thread."""
    page = source.page or ""
    return kind_of(page) is PageKind.PROJECT and any(each and names(each, name_of(page)) for each in titles)


async def _brain(session: AsyncSession) -> _Brain:
    try:
        pages = await pages_now(session)
    except BrainUnavailableError:
        # Then no link lets anything go
        pages = Pages({}, frozenset())
    page, company_page = BrainPage, select(BrainPage.id, BrainPage.path).subquery()
    query = (
        select(page.path, company_page.c.path)
        .join(Person, Person.page_id == page.id)
        .join(Organisation, Organisation.id == Person.organisation_id)
        .join(company_page, company_page.c.id == Organisation.page_id)
    )
    companies = {row[0]: row[1] for row in await session.execute(query)}
    return _Brain(pages, await outside_page_links(session), companies)


async def _person(session: AsyncSession, brain: _Brain, person_id: UUID) -> _Reached:
    """Someone you send it to yourself."""
    company_page = aliased(BrainPage)
    query = (
        select(Person.name, BrainPage.path, company_page.path)
        .outerjoin(BrainPage, BrainPage.id == Person.page_id)
        .outerjoin(Organisation, Organisation.id == Person.organisation_id)
        .outerjoin(company_page, company_page.id == Organisation.page_id)
        .where(Person.id == person_id)
    )
    if (row := (await session.execute(query)).first()) is None:
        return _Reached("someone you no longer know", ())
    circle = frozenset(each for each in (row[1], row[2]) if each)
    return _Reached(row[0], (_Known(row[0], circle, brain.projects_of(circle)),))


async def _reached(session: AsyncSession, brain: _Brain, recipient: Recipient) -> _Reached:
    address = ContactAddress
    theirs = (
        address.channel == Channel.EMAIL,
        func.lower(address.address) == func.lower(recipient.address),
        # What someone claims makes nobody known
        address.claimed_by.is_(None),
    )
    company_page = aliased(BrainPage)
    people = (
        select(Person.name, BrainPage.path, company_page.path)
        .join(address, address.person_id == Person.id)
        .outerjoin(BrainPage, BrainPage.id == Person.page_id)
        .outerjoin(Organisation, Organisation.id == Person.organisation_id)
        .outerjoin(company_page, company_page.id == Organisation.page_id)
    )
    companies = (
        select(Organisation.name, literal(None), BrainPage.path)
        .join(address, address.organisation_id == Organisation.id)
        .join(BrainPage, BrainPage.id == Organisation.page_id)
    )
    known = []
    for query in (people, companies):
        for name, page, company in (await session.execute(query.where(*theirs).order_by(address.id))).all():
            circle = frozenset(each for each in (page, company) if each)
            known.append(_Known(name_of(company) if company else name, circle, brain.projects_of(circle)))
    return _Reached(recipient.address, tuple(known))
