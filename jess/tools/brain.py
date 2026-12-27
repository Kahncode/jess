"""
The tools on the brain (features §16): search it, read a page, and keep, link, correct or forget what Jess knows.

What a run may do, and how sure Jess is of a fact, is checked by the commands (`jess.commands.brain.in_runs`). Once the
run read someone else's words, a correction, a deletion and the core facts are a card, raised here.
"""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.brain.facts import (
    CorrectFact,
    FactFrom,
    FactNotFoundError,
    FactText,
    ForgetFact,
    RememberFact,
    SaidWords,
)
from jess.commands.brain.files import BrainUnavailableError
from jess.commands.brain.in_runs import RunAtWork, run_at_work
from jess.commands.brain.index import BrainIndex
from jess.commands.brain.keeping import NewFact, how_known, keep_fact, said_in
from jess.commands.brain.known import Confidence
from jess.commands.brain.loaded import LinkedPage, LoadedPage, PageRead, pages_now
from jess.commands.brain.pages import CreatePage, LinkPages
from jess.commands.brain.paths import CORE_FACTS, PageKind
from jess.commands.brain.recorded import brain_files
from jess.commands.brain.search import QUERY_MAX_LENGTH, SearchWay, search_brain
from jess.commands.decisions.raising import RaiseApproval
from jess.commands.layer import Actor, execute
from jess.commands.people.persons import StartPage
from jess.commands.proposals.brain import propose_fact
from jess.outside.sources import Whose, declare
from jess.settings import get_settings
from jess.tools.asking import Asked, asked
from jess.tools.registry import NOT_SUB_RUNS, Call, Result, tool

PageName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class _Wanted(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SearchWanted(_Wanted):
    # Words, or a question
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=QUERY_MAX_LENGTH)]
    limit: Annotated[int, Field(ge=1, le=20)] = 8


class PageFound(LoadedPage):
    kind: PageKind
    # Some of its text: read the page for how each fact is known
    passage: str


class PagesFound(BaseModel):
    # `files`: only words were looked for, so a page that says it in others may be missing
    way: SearchWay
    pages: list[PageFound]


class PageWanted(_Wanted):
    # Its path, as a search gives it, or its name
    page: PageName


class LinkWanted(PageWanted):
    to: PageName


class FactWanted(PageWanted):
    # The fact, as the page says it now
    fact: FactText


class CorrectWanted(FactWanted):
    text: FactText
    # The user's own words that say it, copied from their message. Null: they didn't say it
    said: SaidWords | None = None
    # What it was worked out from
    source: FactFrom | None = None


class FactKept(BaseModel):
    page: LinkedPage
    # `stated`: the user said it. `inferred`: you worked it out. `claimed`: someone else says so
    known: Confidence
    # False: the page said it already
    new: bool


class PageChanged(BaseModel):
    page: LinkedPage


declare(PageFound, Whose.ROW)
declare(PageRead, Whose.ROW)
declare(LinkedPage, Whose.ROW)


@tool(
    "brain_search",
    "Search what you know of people, companies, projects and decisions: words, or a question. When nothing answers it,"
    " you don't know.",
    SearchWanted,
    answers=PagesFound,
)
async def search(call: Call, wanted: SearchWanted) -> Result:
    try:
        async with call.transaction() as session:
            files = brain_files(session)
        index = BrainIndex(get_settings().brain)
        try:
            # No transaction is open while GBrain answers
            found = await search_brain(files, index, wanted.query, wanted.limit)
        finally:
            await index.close()
        async with call.transaction() as session:
            pages = await pages_now(session)
    except BrainUnavailableError:
        call.held.unsearched = True
        raise
    there = [
        PageFound(**dict(pages.loaded(each.path)), kind=each.kind, passage=each.passage)
        for each in found.results
        if each.path in pages.content
    ]
    return Result(f"Found {len(there)}", PagesFound(way=found.way, pages=there))


@tool("brain_read", "Read a page whole, by its path or name.", PageWanted, answers=PageRead)
async def read(call: Call, wanted: PageWanted) -> Result:
    try:
        async with call.transaction() as session:
            pages = await pages_now(session)
    except BrainUnavailableError:
        call.held.unsearched = True
        raise
    path = pages.find(wanted.page)
    return Result("Read a page", pages.read(path))


@tool(
    "brain_remember",
    "Keep one lasting fact, in a short sentence, on the page of the person, company, project or subject it is about."
    " The page is made when there is none: search first for the name it has. When several people have the name, give the"
    " person's id. When the user said it, copy their words in"
    " `said`; otherwise say what it comes from in `source`. The core facts are only about the user, and for what most"
    " conversations need: when they are full, shorten them with brain_correct and brain_forget, then try again.",
    NewFact,
    given_to=NOT_SUB_RUNS,
    answers=(FactKept, Asked),
    commands=(CreatePage, StartPage, RememberFact, RaiseApproval),
)
async def remember(call: Call, new: NewFact) -> Result:
    async with call.transaction() as session:
        run = await _run(session)
        if run.tainted and new.kind is PageKind.CORE:
            known = how_known(run, new.text, await said_in(session, run, new.said), new.source)
            return asked(await propose_fact(session, CORE_FACTS, None, known.text))
        kept = await keep_fact(session, run, new)
        page = (await pages_now(session)).named(kept.path)
    said = "Remembered a fact" if kept.new else "Knew it already"
    return Result(said, FactKept(page=page, known=kept.confidence, new=kept.new))


@tool(
    "brain_link",
    "Link a page to another, both there already: a person to their company, a decision to its project.",
    LinkWanted,
    given_to=NOT_SUB_RUNS,
    answers=PageChanged,
    commands=(LinkPages,),
)
async def link(call: Call, wanted: LinkWanted) -> Result:
    async with call.transaction() as session:
        pages = await pages_now(session)
        path = pages.find(wanted.page)
        await execute(session, LinkPages(path=path, to=pages.find(wanted.to)), actor=Actor.JESS)
    return Result("Linked two pages", PageChanged(page=pages.named(path)))


@tool(
    "brain_correct",
    "Replace a fact of a page with what is right. After reading someone else's words, it is a card the user answers.",
    CorrectWanted,
    given_to=NOT_SUB_RUNS,
    answers=(FactKept, Asked),
    commands=(CorrectFact, RaiseApproval),
)
async def correct(call: Call, wanted: CorrectWanted) -> Result:
    async with call.transaction() as session:
        run, (path, fact, page) = await _run(session), await _fact(session, wanted)
        known = how_known(run, wanted.text, await said_in(session, run, wanted.said), wanted.source)
        if run.tainted:
            return asked(await propose_fact(session, path, fact, known.text))
        command = CorrectFact(
            path=path,
            fact_text=fact,
            text=known.text,
            confidence=known.confidence,
            source=known.source,
            said=wanted.said if known.confidence is Confidence.STATED else None,
        )
        await execute(session, command, actor=Actor.JESS)
    return Result("Corrected a fact", FactKept(page=page, known=known.confidence, new=True))


@tool(
    "brain_forget",
    "Delete a fact of a page: when the user asks, or when it is wrong or stale. After reading someone else's words, it"
    " is a card the user answers.",
    FactWanted,
    given_to=NOT_SUB_RUNS,
    answers=(PageChanged, Asked),
    commands=(ForgetFact, RaiseApproval),
)
async def forget(call: Call, wanted: FactWanted) -> Result:
    async with call.transaction() as session:
        run, (path, fact, page) = await _run(session), await _fact(session, wanted)
        if run.tainted:
            return asked(await propose_fact(session, path, fact, None))
        await execute(session, ForgetFact(path=path, text=fact), actor=Actor.JESS)
    return Result("Forgot a fact", PageChanged(page=page))


async def _run(session: AsyncSession) -> RunAtWork:
    run = await run_at_work(session)
    assert run is not None  # noqa: S101 - a tool is called in a run
    return run


async def _fact(session: AsyncSession, wanted: FactWanted) -> tuple[str, str, LinkedPage]:
    pages = await pages_now(session)
    path = pages.find(wanted.page)
    if (fact := pages.fact(path, wanted.fact)) is None:
        raise FactNotFoundError
    return path, fact, pages.named(path)
