"""`/api/writing`: how you write (features §14, D145): the page with its parts, its history, and the interview."""

from datetime import datetime
from http import HTTPStatus
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict

from jess.api.dependencies import Session
from jess.api.guard import unlogged
from jess.api.written import Written
from jess.chat.interview import InterviewChat, open_interview
from jess.chat.turns import Turns
from jess.commands import Actor, execute
from jess.commands.writing.commands import AddPart, ChangePart, RemovePart, WriteEverywhere, WritingView, read_writing
from jess.commands.writing.interviews import InterviewView, read_interview
from jess.commands.writing.kept import read_history
from jess.commands.writing.page import NewPart, PartText
from jess.commands.writing.so_far import InterviewSoFar, read_so_far

router = APIRouter(prefix="/writing", tags=["writing"])
_ADDED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.NOT_FOUND: {"description": "No such part, or no such account, person or company it names"},
    HTTPStatus.CONFLICT: {"description": "`name_taken`; `too_many`: parts"},
    HTTPStatus.UNPROCESSABLE_CONTENT: {"description": "`too_long`: over its cap, with its `length` and the `cap`"},
    HTTPStatus.SERVICE_UNAVAILABLE: {
        "description": "`writing_unavailable`: the file can't be read or written. `writing_unreadable`: edited by hand"
        " into something that isn't the page"
    },
}
_CHANGED = _ADDED | {
    HTTPStatus.CONFLICT: {"description": "`part_changed`: saved elsewhere since, with both versions; `name_taken`"}
}


class ChangedPart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    part: NewPart
    base_version: str


class EverywhereText(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: PartText
    base_version: str


class WritingCommit(BaseModel):
    """A change of the page, by you, by an undo or in its file."""

    id: str
    at: datetime
    summary: str


@router.get("", responses={HTTPStatus.SERVICE_UNAVAILABLE: _ADDED[HTTPStatus.SERVICE_UNAVAILABLE]})
@unlogged
async def get_writing(session: Session) -> WritingView:
    """The page: the part for everywhere, always there, then the others. Each has the version a save starts from."""
    return await read_writing(session)


@router.get("/history")
@unlogged
async def get_history(session: Session) -> list[WritingCommit]:
    """The latest 200 changes, the newest first."""
    return [WritingCommit(id=each.id, at=each.at, summary=each.summary) for each in await read_history(session)]


@router.put("/everywhere", responses=_CHANGED)
@unlogged
async def save_everywhere(session: Session, body: EverywhereText) -> Written[WritingView]:
    command = WriteEverywhere(text=body.text, base_version=body.base_version)
    return Written.of(await execute(session, command, actor=Actor.YOU))


@router.post("/parts", responses=_ADDED)
@unlogged
async def add_part(session: Session, body: NewPart) -> Written[WritingView]:
    return Written.of(await execute(session, AddPart(part=body), actor=Actor.YOU))


@router.put("/parts/{part_id}", responses=_CHANGED)
@unlogged
async def change_part(session: Session, part_id: UUID, body: ChangedPart) -> Written[WritingView]:
    """The part whole: what is left out of it no longer limits it."""
    command = ChangePart(part_id=part_id, part=body.part, base_version=body.base_version)
    return Written.of(await execute(session, command, actor=Actor.YOU))


@router.delete("/parts/{part_id}", responses=_CHANGED)
@unlogged
async def remove_part(session: Session, part_id: UUID, base_version: Annotated[str, Query()]) -> Written[WritingView]:
    command = RemovePart(part_id=part_id, base_version=base_version)
    return Written.of(await execute(session, command, actor=Actor.YOU))


@router.get("/interview")
@unlogged
async def get_interview(session: Session) -> InterviewView | None:
    """The last one: whether your emails are being read, it waits for you, or it is done. Null: none yet."""
    return await read_interview(session)


@router.get("/interview/so-far")
@unlogged
async def get_so_far(session: Session) -> InterviewSoFar | None:
    """What the last one gathered, by part: your emails' habits, and what you answered. Nothing is saved before the end."""
    return await read_so_far(session)


@router.post("/interview")
@unlogged
async def start_interview(request: Request, session: Session) -> InterviewChat:
    """
    Begin the interview, or go on where you left it.

    While it is `reading` your emails, ask again once it is `ready`: its chat then opens, as any other of `/api/chats`.
    """
    turns: Turns = request.app.state.turns
    opened = await open_interview(session)
    await turns.start_after(session, opened.run_id)
    return opened
