"""
What the weekly tidying writes by itself (features §16, D172): two pages made one, and a link to nothing mended.

Each checks whose pages it touches, whatever asks for it: a page with a line of yours, the core facts and a page with
parts marked for Jess are never changed, not even for a link that would follow. Two people or two companies become one
only when neither gets an address you would have to trust: by their name alone, nobody is anyone else (D146).
"""

from collections.abc import Iterable, Mapping
from typing import Self
from uuid import UUID

from sqlalchemy import func, select, true, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.conflicts import reword_facts
from jess.commands.brain.in_runs import run_at_work
from jess.commands.brain.merging import merge_pages, merged
from jess.commands.brain.named import forget_person
from jess.commands.brain.page import Page
from jess.commands.brain.pages import BrainCommand, CreatePage, PagePath, page_view
from jess.commands.brain.paths import NAME_MAX_LENGTH, PageKind, kind_of, link_to, name_of, resolve
from jess.commands.brain.read import PageNotFoundError, PageView
from jess.commands.brain.recorded import brain_files, in_files, write_page
from jess.commands.layer import Actor, CommandError, Done, execute
from jess.commands.people.moving import Whose, join_companies, join_people
from jess.commands.people.views import at_page, get_person
from jess.commands.tidying.written import only_jess_wrote
from jess.db.brain_models import BrainPage
from jess.db.contact_models import KeepInTouch
from jess.db.people_models import ContactAddress, Organisation, Person
from jess.db.routine_models import RoutinePart, RoutineRunPart
from jess.db.scheduling_models import OpeningHours


class YoursTooError(CommandError):
    status = 403
    code = "yours_too"

    def __init__(self) -> None:
        super().__init__("A page this would change has a line of yours, so only you change it")


class NotTheSameError(CommandError):
    code = "not_the_same"

    def __init__(self) -> None:
        super().__init__("These two pages can't be said to be about the same person or thing")


class LinkLeadsError(CommandError):
    code = "link_leads"

    def __init__(self) -> None:
        super().__init__("This page has no such link to nothing")


class MergePages(BrainCommand[PageView]):
    """The page at `gone` becomes part of the one at `path`: its facts, its history, the links to it and whose it is."""

    command = "brain.merge_pages"
    path: PagePath
    gone: PagePath

    async def apply(self, session: AsyncSession) -> Done[PageView]:
        pages = await in_files(brain_files(session).pages)
        if self.path not in pages or self.gone not in pages:
            raise PageNotFoundError
        if self.path == self.gone or kind_of(self.path) is not kind_of(self.gone):
            raise NotTheSameError
        await _refuse_unless_mine(session, pages, {self.gone, *merged(pages, self.gone, self.path).pages})
        await self._refuse_for_routines(session)
        if (kind := kind_of(self.path)) is PageKind.PERSON:
            await self._join_people(session)
        elif kind is PageKind.COMPANY:
            await self._join_companies(session)
        summary = f'Merged the page "{name_of(self.gone)}" into "{name_of(self.path)}"'
        await merge_pages(session, pages, self.gone, self.path, summary)
        return Done(summary, await page_view(session, self.path))

    async def _refuse_for_routines(self, session: AsyncSession) -> None:
        """A page a routine writes on, or copies, is one you chose."""
        gone = select(BrainPage.id).where(BrainPage.path == self.gone).scalar_subquery()
        for column in (RoutinePart.page_id, RoutineRunPart.page_id, RoutineRunPart.template_id):
            if (await session.execute(select(column).where(column == gone).limit(1))).first():
                raise YoursTooError

    async def _join_people(self, session: AsyncSession) -> None:
        ids = [await at_page(session, Person, each) for each in (self.path, self.gone)]
        held = {each: await get_person(session, each, alone=True) for each in sorted(ids)}
        person, other = held[ids[0]], held[ids[1]]
        await _refuse_new_addresses(session, ContactAddress.person_id, person.id, other.id)
        if None not in (person.organisation_id, other.organisation_id) and (
            person.organisation_id != other.organisation_id
        ):
            raise NotTheSameError
        for table, known in ((OpeningHours, OpeningHours.claimed_by.is_(None)), (KeepInTouch, true())):
            both = select(func.count()).select_from(table).where(table.person_id.in_(ids), known)
            if (await session.execute(both)).scalar_one() > 1:
                raise NotTheSameError
        await join_people(session, person, other)
        # Its row goes with it, so it is nobody's page first
        await session.execute(update(Person).where(Person.id == other.id).values(page_id=None))
        await forget_person(session, other.id)

    async def _join_companies(self, session: AsyncSession) -> None:
        company, other = [await at_page(session, Organisation, each) for each in (self.path, self.gone)]
        await _refuse_new_addresses(session, ContactAddress.organisation_id, company, other)
        await join_companies(session, company, other)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        paths = [await _example(session, PageKind.COMPANY) for _ in range(2)]
        return cls(path=paths[0], gone=paths[1])


class MendLink(BrainCommand[PageView]):
    """A link of a page that leads nowhere leads to the page it meant."""

    command = "brain.mend_link"
    path: PagePath
    link: str
    to: PagePath

    async def apply(self, session: AsyncSession) -> Done[PageView]:
        pages = await in_files(brain_files(session).pages)
        if self.path not in pages or self.to not in pages:
            raise PageNotFoundError
        await _refuse_unless_mine(session, pages, {self.path})
        before = Page.read(pages[self.path])
        if self.link not in before.links or resolve(self.link, self.path, pages) is not None:
            raise LinkLeadsError
        page = before.with_links_to(link_to(self.to, self.path, pages), lambda link: link == self.link)
        await reword_facts(session, self.path, before, page)
        summary = f'Mended a link of "{name_of(self.path)}" to "{name_of(self.to)}"'
        await write_page(session, self.path, pages[self.path], page, summary)
        return Done(summary, await page_view(session, self.path))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        to = await _example(session, PageKind.NOTE)
        # A name no page has: without its last sign
        link = name_of(to)[: NAME_MAX_LENGTH - 1][:-1]
        return cls(path=await _example(session, PageKind.NOTE, f"See [[{link}]].\n"), link=link, to=to)


async def _refuse_unless_mine(session: AsyncSession, pages: Mapping[str, bytes], paths: Iterable[str]) -> None:
    touched = {path: pages[path] for path in paths}
    if await only_jess_wrote(session, touched) != touched.keys():
        raise YoursTooError


async def _refuse_new_addresses(session: AsyncSession, whose: Whose, one: UUID, other: UUID) -> None:
    """
    When each has a known address the other hasn't, only you, or your contacts, say they are the same (D146).

    After reading someone else's words, one having any more than the other is enough: a claim never gives an address.
    """
    row = ContactAddress
    query = select(whose, row.channel, func.lower(row.address)).where(whose.in_([one, other]), row.claimed_by.is_(None))
    known: dict[UUID, set[tuple[str, str]]] = {one: set(), other: set()}
    for of, channel, address in (await session.execute(query)).all():
        if of is not None:
            known[of].add((channel, address))
    run = await run_at_work(session)
    mine, theirs = known[one], known[other]
    if (mine - theirs and theirs - mine) or (run is not None and run.tainted and mine != theirs):
        raise NotTheSameError


async def _example(session: AsyncSession, kind: PageKind, text: str = "") -> str:
    page = (await CreatePage.example(session)).model_copy(update={"kind": kind, "text": text})
    return (await execute(session, page, actor=Actor.JESS)).value.path
