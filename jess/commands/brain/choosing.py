"""
"Which is right?" (features §16, D172): the question about two facts of a page that contradict each other.

It waits at the top of the page: no card and no notification. Your answer is something you said: the fact you choose is
yours and the other goes, or both are yours. Dismissed or answered, the same two never ask again.
"""

import uuid
from typing import Annotated, ClassVar, Self
from uuid import UUID

from pydantic import Field
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.facts import FactNotFoundError, FactText
from jess.commands.brain.page import Page
from jess.commands.brain.pages import BrainCommand, PagePath, example_page, page_view, read_content
from jess.commands.brain.paths import CORE_FACTS, BadPathError, name_of
from jess.commands.brain.provenance import digest_of, drop_source
from jess.commands.brain.read import PageView
from jess.commands.brain.recorded import today, write_page
from jess.commands.layer import Actor, CommandError, Done, NotFoundError, execute
from jess.db.brain_models import BrainPage, FactConflict
from jess.db.user import require_user


class AskedAlreadyError(CommandError):
    code = "asked_already"

    def __init__(self) -> None:
        super().__init__("These two were asked about already")


class ConflictNotFoundError(NotFoundError):
    code = "conflict_not_found"

    def __init__(self) -> None:
        super().__init__("This was answered already, or the page no longer says both")


class AskWhich(BrainCommand[PageView]):
    """Ask, on their page, which of two facts is right. Never about the core facts."""

    command = "brain.ask_which"
    apart: ClassVar[bool] = True
    path: PagePath
    one: FactText
    other: FactText

    async def apply(self, session: AsyncSession) -> Done[PageView]:
        if self.path == CORE_FACTS:
            raise BadPathError(self.path)
        pair = digest_of(self.one), digest_of(self.other)
        there = {digest_of(fact.text) for fact in Page.read(await read_content(session, self.path) or b"").facts}
        if pair[0] == pair[1] or not there.issuperset(pair):
            raise FactNotFoundError
        page_id = (await session.execute(select(BrainPage.id).where(BrainPage.path == self.path))).scalar_one()
        asked = select(FactConflict.one, FactConflict.other).where(FactConflict.page_id == page_id)
        if set(pair) in [set(each) for each in (await session.execute(asked)).all()]:
            raise AskedAlreadyError
        values = {"id": uuid.uuid7(), "user_id": await require_user(session), "page_id": page_id}
        await session.execute(insert(FactConflict).values(**values, one=pair[0], other=pair[1]))
        summary = f'Found two facts that disagree about "{name_of(self.path)}"'
        return Done(summary, await page_view(session, self.path))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        page = await example_page(session, "## Facts\n- Opens at nine\n- Opens at ten")
        return cls(path=page.path, one=page.facts[0].text, other=page.facts[1].text)


class ChooseFact(BrainCommand[PageView]):
    """
    Your answer: the facts that are right, one or both, which you said from now on; the one left out goes.

    None is right: the question is dismissed, and the page stays as it is.
    """

    command = "brain.choose_fact"
    only_yours = True
    conflict_id: UUID
    right: Annotated[list[FactText], Field(max_length=2)]

    async def apply(self, session: AsyncSession) -> Done[PageView]:
        query = select(BrainPage.path).join(FactConflict, FactConflict.page_id == BrainPage.id)
        query = query.where(FactConflict.id == self.conflict_id, FactConflict.settled.is_(False))
        if (path := (await session.execute(query)).scalar_one_or_none()) is None:
            raise ConflictNotFoundError
        asked = next((each for each in (await page_view(session, path)).conflicts if each.id == self.conflict_id), None)
        if asked is None:
            raise ConflictNotFoundError
        chosen = {digest_of(text) for text in self.right}
        if not chosen <= {digest_of(fact.text) for fact in asked.facts}:
            raise FactNotFoundError
        summary = f'Said which fact is right about "{name_of(path)}"'
        if chosen:
            await self._keep(session, path, chosen, [fact.text for fact in asked.facts], summary)
        else:
            summary = f'Left two facts as they are about "{name_of(path)}"'
        await session.execute(update(FactConflict).where(FactConflict.id == self.conflict_id).values(settled=True))
        return Done(summary, await page_view(session, path))

    async def _keep(self, session: AsyncSession, path: str, chosen: set[str], both: list[str], summary: str) -> None:
        content, on = await read_content(session, path), await today(session)
        page: Page | None = Page.read(content or b"")
        for text in both:
            right = digest_of(text) in chosen
            page = (page.confirming(text, on) if right else page.forgetting(text)) if page is not None else None
            if not right:
                await drop_source(session, path, text)
        if page is None:
            raise FactNotFoundError
        await write_page(session, path, content, page, summary)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        ask = await AskWhich.example(session)
        page = (await execute(session, ask, actor=Actor.JESS)).value
        return cls(conflict_id=page.conflicts[0].id, right=[ask.other])
