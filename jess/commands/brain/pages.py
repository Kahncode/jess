"""Pages of the brain: created, saved as a whole, linked and deleted (features §16)."""

import uuid
from collections.abc import Mapping
from typing import Annotated, Any, Self
from uuid import UUID

from pydantic import AfterValidator, StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.conflicts import with_conflicts
from jess.commands.brain.files import version_of
from jess.commands.brain.identity import id_of, with_id
from jess.commands.brain.in_runs import FactsOnlyError, refuse_unless_yours_to_change, run_at_work
from jess.commands.brain.named import has_row, without_page
from jess.commands.brain.page import Page
from jess.commands.brain.paths import (
    CORE_FACTS,
    SUFFIX,
    BadPathError,
    PageKind,
    folder_of,
    link_to,
    name_of,
    new_path,
    page_path,
    resolve,
    same_name,
)
from jess.commands.brain.read import PageNotFoundError, PageView, given_back, read_page
from jess.commands.brain.recorded import (
    brain_files,
    in_files,
    is_current,
    known_by_writing,
    rename_page,
    settle,
    write_page,
)
from jess.commands.items.common import Body
from jess.commands.layer import Actor, Command, CommandError, Done, execute

PagePath = Annotated[str, AfterValidator(page_path)]
PageTitle = Annotated[str, StringConstraints(strip_whitespace=True)]


class PageExistsError(CommandError):
    code = "page_exists"

    def __init__(self, path: str) -> None:
        super().__init__(f'There is a page named "{name_of(path)}" there already')
        self.path = path

    def details(self) -> dict[str, Any]:
        return {"path": self.path}


class SeveralPeopleError(CommandError):
    """A page, or a fact, for a name several people have: whose it is isn't guessed."""

    code = "several_people"

    def __init__(self, name: str, people: list[UUID]) -> None:
        super().__init__(f'Several people are named "{name}": say which one, by their id')
        self.people = people

    def details(self) -> dict[str, Any]:
        return {"people": [str(each) for each in self.people]}


class PageChangedError(CommandError):
    """The page changed, or was deleted, since the save started: nothing was saved. Both versions come back."""

    code = "page_changed"

    def __init__(self, yours: str, current: Page | None) -> None:
        super().__init__("This page changed while you were writing: yours isn't saved")
        self.yours, self.current = yours, current

    def details(self) -> dict[str, Any]:
        content = None if self.current is None else self.current.content()
        text = None if content is None else content.decode("utf-8", errors="replace")
        return {"yours": self.yours, "current": {"text": text, "version": version_of(content)}}


class BrainCommand[T](Command[T]):
    """A command on the brain: what you changed on the server by hand is committed first, as your own change."""

    async def prepare(self, session: AsyncSession) -> None:
        await settle(session)


async def read_content(session: AsyncSession, path: str) -> bytes | None:
    """The page's file. None: not written yet, which only the core facts page may be."""
    files = brain_files(session)
    content = await in_files(lambda: files.read(path))
    if content is None and path != CORE_FACTS:
        raise PageNotFoundError
    return content


async def page_view(session: AsyncSession, path: str) -> PageView:
    files = brain_files(session)
    return await with_conflicts(session, await in_files(lambda: read_page(files, path)))


class CreatePage(BrainCommand[PageView]):
    """Create a page in its kind's folder. `text` is what is known: a summary, and facts under `## Facts`."""

    command = "brain.create_page"
    kind: PageKind
    name: PageTitle
    text: Body = ""

    async def apply(self, session: AsyncSession) -> Done[PageView]:
        if self.kind is PageKind.CORE:
            raise PageExistsError(CORE_FACTS)
        if self.text.strip() and await run_at_work(session) is not None:
            raise FactsOnlyError
        path, files = new_path(self.kind, self.name), brain_files(session)
        there = next((p for p in await in_files(files.pages) if same_name(p) == same_name(path)), None)
        if there is not None:
            raise PageExistsError(there)
        if self.kind is PageKind.PERSON and len(waiting := await without_page(session, self.name)) > 1:
            raise SeveralPeopleError(self.name, waiting)
        body = f"{self.text.strip()}\n" if self.text.strip() else ""
        page = Page.of(f"---\ntype: {self.kind}\n---\n{body}")
        page = page.with_new_facts_known(Page.of(""), await known_by_writing(session))
        if has_row(path):
            page = with_id(page, uuid.uuid7())
        summary = f'Added the page "{name_of(path)}"'
        await write_page(session, path, None, page, summary)
        return Done(summary, await page_view(session, path))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:  # noqa: ARG003
        return cls(kind=PageKind.NOTE, name=f"Example {uuid.uuid7()}")


async def example_page(session: AsyncSession, text: str = "") -> PageView:
    page = await CreatePage.example(session)
    page = page.model_copy(update={"text": text or "A note.\n\n## Facts\n- Opens at nine"})
    return (await execute(session, page, actor=Actor.YOU)).value


class SavePage(BrainCommand[PageView]):
    """
    Save a page's whole text, started from `base_version`: None for a core facts page not written yet.

    A fact line that is new or changed is something you said, when you save; one left as it was keeps what it says.
    """

    command = "brain.save_page"
    path: PagePath
    text: Body
    base_version: str | None

    async def apply(self, session: AsyncSession) -> Done[PageView]:
        files = brain_files(session)
        content = await in_files(lambda: files.read(self.path))
        if content is None and self.base_version is None and self.path != CORE_FACTS:
            raise PageNotFoundError
        current = None if content is None else Page.read(content)
        if not is_current(session, self.path, self.base_version, content):
            raise PageChangedError(self.text, current)
        before = current or Page.of("")
        page = given_back(self.text, before).with_new_facts_known(before, await known_by_writing(session))
        # Who the page is about isn't a matter of its text
        page = with_id(page, id_of(before))
        summary = f'Changed the page "{name_of(self.path)}"'
        await write_page(session, self.path, content, page, summary)
        return Done(summary, await page_view(session, self.path))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        page = await example_page(session)
        return cls(path=page.path, text=f"{page.text}- Closes at noon\n", base_version=page.version)


class LinkPages(BrainCommand[PageView]):
    """Link a page to another, once. The other page shows the link too."""

    command = "brain.link"
    path: PagePath
    to: PagePath

    async def apply(self, session: AsyncSession) -> Done[PageView]:
        if self.path == CORE_FACTS:
            await refuse_unless_yours_to_change(session)
        content = await read_content(session, self.path)
        page, pages = Page.read(content or b""), await in_files(brain_files(session).pages)
        if self.to not in pages:
            raise PageNotFoundError
        summary = f'Linked "{name_of(self.path)}" to "{name_of(self.to)}"'
        if self.to != self.path and not any(resolve(link, self.path, pages) == self.to for link in page.links):
            page = page.with_link(link_to(self.to, self.path, pages))
            await write_page(session, self.path, content, page, summary)
        return Done(summary, await page_view(session, self.path))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        page, other = await example_page(session), await example_page(session)
        return cls(path=page.path, to=other.path)


class RenamePage(BrainCommand[PageView]):
    """Give a page another name, in its folder. Links to it follow, and a person or a company stays the same one."""

    command = "brain.rename_page"
    path: PagePath
    name: PageTitle

    async def apply(self, session: AsyncSession) -> Done[PageView]:
        if self.path == CORE_FACTS:
            raise BadPathError(self.path)
        await read_content(session, self.path)
        pages = await in_files(brain_files(session).pages)
        to = page_path(f"{folder_of(self.path)}/{self.name}{SUFFIX}".removeprefix("/"))
        summary = f'Renamed the page "{name_of(self.path)}" to "{self.name}"'
        if to != self.path:
            there = next((p for p in pages if p != self.path and same_name(p) == same_name(to)), None)
            if there is not None:
                raise PageExistsError(there)
            linking = linking_to(self.path, to, pages)
            await rename_page(session, self.path, to, linking, summary)
        return Done(summary, await page_view(session, to))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        page, other = await example_page(session), await example_page(session)
        await execute(session, LinkPages(path=other.path, to=page.path), actor=Actor.YOU)
        return cls(path=page.path, name=f"Renamed {uuid.uuid7()}")


def linking_to(path: str, to: str, pages: Mapping[str, bytes]) -> dict[str, Page]:
    """The pages with a link to it, each naming where it is from now on."""
    after = [to if each == path else each for each in pages]
    found = {}
    for source, content in pages.items():
        page = Page.read(content)
        if any(resolve(link, source, pages) == path for link in page.links):
            name = link_to(to, to if source == path else source, after)
            found[source] = page.with_links_to(name, lambda link, by=source: resolve(link, by, pages) == path)
    return found


class DeletePage(BrainCommand[None]):
    """Delete a page. Links to it stay, and lead nowhere until a page has its name again."""

    command = "brain.delete_page"
    path: PagePath

    async def apply(self, session: AsyncSession) -> Done[None]:
        content = await read_content(session, self.path)
        summary = f'Deleted the page "{name_of(self.path)}"'
        await write_page(session, self.path, content, None, summary)
        return Done(summary, None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(path=(await example_page(session)).path)
