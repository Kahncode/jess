"""
The web (tech §5.4, D180): a question for a researcher, and its two tools, to search and to open a page.

No run reads the web but a researcher, a sub-run with nothing of yours but its question. It opens only addresses it was
given, word for word. None of this ever asks you: what is limited is where it may go.
"""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from jess.commands.layer import CommandError
from jess.commands.runs.leases import HeldRun
from jess.commands.runs.on_the_web import OnTheWeb, PageRead
from jess.outside.sources import Whose, declare
from jess.tools.registry import NOT_SUB_RUNS, RESEARCHERS, Call, Result, tool
from jess.web.addresses import NotGivenError, OutsideRulesError, addresses_in, checked, same, spellings
from jess.web.reading import PageUnreadError, read_page
from jess.web.report import Report
from jess.web.searching import search

# What a model reads of a page at once
_PART = 30_000
_TITLE, _EXCERPT, _SAID = 300, 1_000, 100


class Question(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2_000)]


class Query(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]


class PageWanted(BaseModel):
    model_config = ConfigDict(extra="forbid")
    address: Annotated[str, StringConstraints(min_length=1, max_length=5_000)]
    # A long page comes in parts
    part: Annotated[int, Field(ge=1, le=100)] = 1


class WebResult(BaseModel):
    address: str
    title: str
    text: str


class WebResults(BaseModel):
    results: list[WebResult]


class WebPage(BaseModel):
    address: str
    title: str
    text: str
    part: int
    parts: int


declare(WebResult, Whose.WEB, "address")
declare(WebPage, Whose.WEB, "address")


@tool(
    "web_research",
    "Look something up on the web. A researcher searches and reads pages for you, and answers with what they say, each"
    " claim with its page. It knows nothing of this conversation: write a whole question, with all it needs and nothing"
    " more. To have a page read, put its address in the question as the user gave it.",
    Question,
    answers=Report,
    given_to=NOT_SUB_RUNS,
)
async def web_research(call: Call, wanted: Question) -> Result:
    from jess.agents.researcher import research  # noqa: PLC0415 - the loop of agents runs these tools

    report = await research(call.held, wanted.question, call.clock)
    call.held.unsearched_web |= report.could_not_search
    if report.could_not_search and not report.claims:
        return Result("Couldn't search the web", report)
    return Result(f"Looked it up on the web: {_counted(len(report.pages), 'page')} used", report)


@tool("web_search", "Search the web.", Query, answers=WebResults, given_to=RESEARCHERS)
async def web_search(call: Call, wanted: Query) -> Result:
    web = _web(call.held)
    try:
        found = await search(call.held, wanted.query, call.clock())
    except CommandError:
        # Whatever stopped it, the report says so: what the researcher writes about it may be dropped
        web.refused += 1
        raise
    web.searched += 1
    results = []
    for each in found:
        try:
            address = checked(each.address).address
        except OutsideRulesError:
            continue
        web.given.add(address)
        results.append(WebResult(address=address, title=each.title[:_TITLE], text=each.text[:_EXCERPT]))
    said = f'Searched the web for "{_short(wanted.query)}": {_counted(len(results), "result")}'
    return Result(said, WebResults(results=results))


@tool(
    "web_open",
    "Open a page of the web and read its text. Only an address from the question, a result or a page you read, copied"
    " whole. `part` is for the rest of a long page.",
    PageWanted,
    answers=WebPage,
    given_to=RESEARCHERS,
)
async def web_open(call: Call, wanted: PageWanted) -> Result:
    web, address = _web(call.held), same(wanted.address)
    if not web.given.intersection(spellings(address)):
        raise NotGivenError
    page = await _read(call.held, web, address)
    parts = [page.text[at : at + _PART] for at in range(0, len(page.text), _PART)]
    number = min(wanted.part, len(parts))
    shown = WebPage(address=page.address, title=page.title, text=parts[number - 1], part=number, parts=len(parts))
    return Result(f"Read {_short(page.address)}", shown)


async def _read(held: HeldRun, web: OnTheWeb, address: str) -> PageRead:
    """Once for each address in a run."""
    asked = checked(address).address
    if asked in web.read:
        return web.read[asked]
    try:
        page = await read_page(held, asked)
    except CommandError as error:
        web.unread[asked] = error.why if isinstance(error, PageUnreadError) else str(error)
        raise
    web.read |= {asked: page, page.address: page}
    web.unread.pop(asked, None)
    web.given |= {page.address, *addresses_in(page.text)}
    return page


def _web(held: HeldRun) -> OnTheWeb:
    if held.web is None:
        raise NotAResearcherError
    return held.web


class NotAResearcherError(CommandError):
    code = "not_a_researcher"

    def __init__(self) -> None:
        super().__init__("Only a researcher reads the web")


def _short(text: str) -> str:
    return text if len(text) <= _SAID else f"{text[:_SAID]}…"


def _counted(many: int, what: str) -> str:
    return f"{many} {what}" if many == 1 else f"{many} {what}s"
