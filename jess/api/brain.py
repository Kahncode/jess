"""
`/api/brain`: the pages of the brain (features §16), read from their files and changed one command at a time.

A page is named by its path in the brain, `companies/Contoso.md`, in the query or the body. What you write here is
something you said. Every route's words are private, so none is logged.
"""

from http import HTTPStatus
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel

from jess.api.dependencies import Session
from jess.api.guard import USER_STATE, unlogged
from jess.api.written import Written
from jess.commands import Actor, execute
from jess.commands.brain.answer import MOST_PAGES, AnswerView, answer_from
from jess.commands.brain.choosing import ChooseFact
from jess.commands.brain.facts import ConfirmFact, CorrectFact, FactText, ForgetFact, RememberFact
from jess.commands.brain.known import Confidence
from jess.commands.brain.pages import CreatePage, DeletePage, LinkPages, PagePath, RenamePage, SavePage, page_view
from jess.commands.brain.paths import page_path
from jess.commands.brain.read import BrainView, PageCommit, PageView, read_brain, read_history
from jess.commands.brain.recorded import brain_files, files_in, in_files
from jess.commands.brain.search import QUERY_MAX_LENGTH, SearchView, search_brain
from jess.jobs import Work

router = APIRouter(prefix="/brain", tags=["brain"])
_NOT_FOUND: dict[int | str, dict[str, Any]] = {
    HTTPStatus.NOT_FOUND: {"description": "`page_not_found`, `fact_not_found` or `conflict_not_found`"},
    HTTPStatus.UNPROCESSABLE_CONTENT: {
        "description": "`page_path`: not a page's path; `too_long`: over the core facts' cap, with `length` and `cap`"
    },
}
_CONFLICT: dict[int | str, dict[str, Any]] = {
    HTTPStatus.CONFLICT: {"description": "`page_changed`: saved elsewhere since, with both texts; `page_exists`"}
}
Path = Annotated[str, Query(max_length=500, description="The page's path in the brain")]


class SaidFact(BaseModel):
    path: PagePath
    text: FactText


class RightFact(SaidFact):
    # What the line says now
    fact_text: FactText


@router.get("")
@unlogged
async def get_brain(session: Session) -> BrainView:
    """Every folder with its pages, those of each kind first."""
    files = brain_files(session)
    return await in_files(lambda: read_brain(files))


@router.get("/search")
@unlogged
async def search_pages(
    request: Request,
    q: Annotated[str, Query(min_length=1, max_length=QUERY_MAX_LENGTH, description="Words, or a question")],
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> SearchView:
    """The pages that answer it, the best first, each with a passage, and which way found them."""
    # No session: GBrain takes its time to answer
    state = request.app.state
    return await search_brain(files_in(state.settings.data.root), state.brain_index, q, limit)


@router.get(
    "/answer",
    responses={
        HTTPStatus.CONFLICT: {"description": "`over_limit`, `no_model`, `no_model_key` or `model_gone`"},
        HTTPStatus.BAD_GATEWAY: {"description": "Why the model gave no answer, such as `model_down`"},
    },
)
@unlogged
async def get_answer(
    request: Request,
    q: Annotated[str, Query(min_length=1, max_length=QUERY_MAX_LENGTH, description="What you want to know")],
) -> AnswerView:
    """What the pages found say of it, in one call of a model, which costs money: only when you ask."""
    # No session: none is held while a model answers
    state = request.app.state
    files = files_in(state.settings.data.root)
    found = await search_brain(files, state.brain_index, q, MOST_PAGES)
    work = Work(state.database, getattr(request.state, USER_STATE))
    return await answer_from(work, state.secrets, [page.path for page in found.results], q)


@router.post("/pages", responses=_CONFLICT)
@unlogged
async def create_page(session: Session, body: CreatePage) -> Written[PageView]:
    return Written.of(await execute(session, body, actor=Actor.YOU))


@router.get("/page", responses=_NOT_FOUND)
@unlogged
async def get_page(session: Session, path: Path) -> PageView:
    return await page_view(session, page_path(path))


@router.put("/page", responses=_NOT_FOUND | _CONFLICT)
@unlogged
async def save_page(session: Session, body: SavePage) -> Written[PageView]:
    """Save the whole text. A fact line you add or change is something you said; the others keep what they say."""
    return Written.of(await execute(session, body, actor=Actor.YOU))


@router.post("/page/rename", responses=_NOT_FOUND | _CONFLICT)
@unlogged
async def rename_page(session: Session, body: RenamePage) -> Written[PageView]:
    """Another name, in the same folder: the links to it follow. A person or a company stays the same one."""
    return Written.of(await execute(session, body, actor=Actor.YOU))


@router.delete("/page", responses=_NOT_FOUND)
@unlogged
async def delete_page(session: Session, path: Path) -> Written[None]:
    return Written.of(await execute(session, DeletePage(path=page_path(path)), actor=Actor.YOU))


@router.get("/page/history", responses=_NOT_FOUND)
@unlogged
async def get_page_history(session: Session, path: Path) -> list[PageCommit]:
    """The latest changes of the page, newest first."""
    files = brain_files(session)
    return await in_files(lambda: read_history(files, page_path(path)))


@router.post("/page/links", responses=_NOT_FOUND)
@unlogged
async def link_pages(session: Session, body: LinkPages) -> Written[PageView]:
    return Written.of(await execute(session, body, actor=Actor.YOU))


@router.post("/page/facts", responses=_NOT_FOUND)
@unlogged
async def remember_fact(session: Session, body: SaidFact) -> Written[PageView]:
    command = RememberFact(path=body.path, text=body.text, confidence=Confidence.STATED)
    return Written.of(await execute(session, command, actor=Actor.YOU))


@router.post("/page/facts/correct", responses=_NOT_FOUND)
@unlogged
async def correct_fact(session: Session, body: RightFact) -> Written[PageView]:
    command = CorrectFact(path=body.path, fact_text=body.fact_text, text=body.text, confidence=Confidence.STATED)
    return Written.of(await execute(session, command, actor=Actor.YOU))


@router.post("/page/facts/forget", responses=_NOT_FOUND)
@unlogged
async def forget_fact(session: Session, body: ForgetFact) -> Written[PageView]:
    return Written.of(await execute(session, body, actor=Actor.YOU))


@router.post("/page/facts/confirm", responses=_NOT_FOUND)
@unlogged
async def confirm_fact(session: Session, body: ConfirmFact) -> Written[PageView]:
    return Written.of(await execute(session, body, actor=Actor.YOU))


@router.post("/page/facts/choose", responses=_NOT_FOUND)
@unlogged
async def choose_fact(session: Session, body: ChooseFact) -> Written[PageView]:
    """Which of two facts that contradict each other is right, or both. None: the question goes, and nothing changes."""
    return Written.of(await execute(session, body, actor=Actor.YOU))
