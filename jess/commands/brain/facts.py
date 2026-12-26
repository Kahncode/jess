"""
The facts of a page, one by one (features §16): remembered, corrected, confirmed and forgotten.

A fact is named by its text. Correcting replaces its line and forgetting deletes it: nothing is struck through, and no
summary in Activity or in the repository's log repeats what a fact said.
"""

from typing import Annotated, Self

from pydantic import AfterValidator, Field, model_validator
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.in_runs import check_fact, refuse_unless_yours_to_change
from jess.commands.brain.known import Confidence, Fact, Known, one_line
from jess.commands.brain.page import Page
from jess.commands.brain.pages import BrainCommand, PagePath, example_page, page_view, read_content
from jess.commands.brain.paths import CORE_FACTS, name_of
from jess.commands.brain.provenance import drop_source, note_source
from jess.commands.brain.read import PageView
from jess.commands.brain.recorded import today, write_page
from jess.commands.layer import Actor, Done, NotFoundError, execute

FactText = Annotated[str, Field(max_length=1000), AfterValidator(one_line), Field(min_length=1)]
FactFrom = Annotated[str, Field(max_length=300), AfterValidator(one_line), Field(min_length=1)]
# Words of a message, to find it by
SaidWords = Annotated[str, Field(min_length=1, max_length=2000)]


class FactNotFoundError(NotFoundError):
    code = "fact_not_found"

    def __init__(self) -> None:
        super().__init__("This page has no such fact any more")


class _KnownFact(BrainCommand[PageView]):
    """A fact to write, with how Jess knows it. A claim names whose it is."""

    path: PagePath
    text: FactText
    confidence: Confidence
    source: FactFrom | None = None
    # Your words it comes from. A run gives them, and they are looked for in its chat (`in_runs`)
    said: SaidWords | None = None

    @model_validator(mode="after")
    def _names_its_source(self) -> Self:
        if self.confidence is Confidence.CLAIMED and self.source is None:
            msg = "A claim names its source"
            raise ValueError(msg)
        if self.confidence is Confidence.CLAIMED and self.path == CORE_FACTS:
            msg = "The core facts are read in every run, so they hold nobody else's claims"
            raise ValueError(msg)
        if self.confidence is Confidence.STATED and self.source is not None:
            msg = "What the user said has no other source"
            raise ValueError(msg)
        return self

    async def fact(self, session: AsyncSession) -> Fact:
        return Fact(self.text, Known(self.confidence, self.source, await today(session)))


async def _write(session: AsyncSession, path: str, was: bytes | None, page: Page | None, did: str) -> Done[PageView]:
    if page is None:
        raise FactNotFoundError
    summary = f'{did} "{name_of(path)}"'
    await write_page(session, path, was, page, summary)
    return Done(summary, await page_view(session, path))


class RememberFact(_KnownFact):
    """Add a fact. One that is there already changes only when Jess now knows it better."""

    command = "brain.remember"

    async def apply(self, session: AsyncSession) -> Done[PageView]:
        by = await check_fact(session, self.path, self.text, self.confidence, self.said)
        content = await read_content(session, self.path)
        before = Page.read(content or b"")
        page = before.with_fact(await self.fact(session))
        done = await _write(session, self.path, content, page, "Remembered a fact about")
        if page != before:
            await note_source(session, self.path, self.text, by)
        return done

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        page = await example_page(session)
        return cls(path=page.path, text="Closes in August", confidence=Confidence.CLAIMED, source="their website")


class CorrectFact(_KnownFact):
    """Replace a fact's line with what is right."""

    command = "brain.correct"
    # What the line says now
    fact_text: FactText

    async def apply(self, session: AsyncSession) -> Done[PageView]:
        await refuse_unless_yours_to_change(session)
        by = await check_fact(session, self.path, self.text, self.confidence, self.said)
        content = await read_content(session, self.path)
        page = Page.read(content or b"").correcting(self.fact_text, await self.fact(session))
        done = await _write(session, self.path, content, page, "Corrected a fact about")
        await drop_source(session, self.path, self.fact_text)
        await note_source(session, self.path, self.text, by)
        return done

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        page = await example_page(session)
        return cls(path=page.path, fact_text=page.facts[0].text, text="Opens at ten", confidence=Confidence.INFERRED)


class ForgetFact(BrainCommand[PageView]):
    """Delete a fact's line, and any entry of the page's history that says the same."""

    command = "brain.forget"
    path: PagePath
    text: FactText

    async def apply(self, session: AsyncSession) -> Done[PageView]:
        await refuse_unless_yours_to_change(session)
        content = await read_content(session, self.path)
        page = Page.read(content or b"").forgetting(self.text)
        done = await _write(session, self.path, content, page, "Forgot a fact about")
        await drop_source(session, self.path, self.text)
        return done

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        page = await example_page(session)
        return cls(path=page.path, text=page.facts[0].text)


class ConfirmFact(BrainCommand[PageView]):
    """Your word that a fact Jess worked out, or someone claims, is right: from now on, you said it."""

    command = "brain.confirm"
    path: PagePath
    text: FactText

    async def apply(self, session: AsyncSession) -> Done[PageView]:
        content = await read_content(session, self.path)
        page = Page.read(content or b"").confirming(self.text, await today(session))
        return await _write(session, self.path, content, page, "Confirmed a fact about")

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        path = (await example_page(session)).path
        guess = RememberFact(path=path, text="Busy on Mondays", confidence=Confidence.INFERRED)
        await execute(session, guess, actor=Actor.JESS)
        return cls(path=path, text=guess.text)
