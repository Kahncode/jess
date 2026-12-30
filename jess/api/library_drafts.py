"""
`/api/library/drafts`: the changes to scripts and skills that wait for you (tech §4.6): list them, use one, drop one.

Using one answers once its checks ran again. 422 `checks_failed` with the `problems`, or 409 `draft_outdated`, or
`edit_waits` when your own change to the skill by hand isn't in use yet: it goes on waiting.
"""

from http import HTTPStatus
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Request

from jess.api.dependencies import Session
from jess.api.guard import USER_STATE
from jess.api.written import Written
from jess.commands import Actor, execute
from jess.commands.library.drafts import DraftView, DropDraft, list_drafts
from jess.commands.library.using_drafts import use_draft
from jess.jobs import Work
from jess.library.bench import Bench

router = APIRouter(prefix="/library/drafts", tags=["library"])
_NOT_FOUND: dict[int | str, dict[str, Any]] = {HTTPStatus.NOT_FOUND: {"description": "No such change waits"}}
_REFUSED = _NOT_FOUND | {
    HTTPStatus.CONFLICT: {
        "description": "What it changes was changed since, in the same place, or by hand and isn't in use yet: it goes on waiting"
    },
    HTTPStatus.UNPROCESSABLE_CONTENT: {"description": "Its checks failed, with the `problems`: it goes on waiting"},
    HTTPStatus.SERVICE_UNAVAILABLE: {"description": "No program can be run now"},
}


@router.get("")
async def get_drafts(session: Session) -> list[DraftView]:
    """Oldest first, each with why, what would be different, and an example of before and after."""
    return await list_drafts(session)


@router.post("/{draft_id}/use", responses=_REFUSED)
async def use(request: Request, draft_id: UUID) -> Written[None]:
    """
    Use it, on the version in use now.

    It is checked, then written in a transaction of its own: the request's would hold the library locked meanwhile.
    """
    state = request.app.state
    work = Work(state.database, getattr(request.state, USER_STATE))
    # It answers you, so it goes before background work
    return Written.of(await use_draft(Bench(work, state.secrets, for_chat=True), draft_id))


@router.post("/{draft_id}/drop", responses=_NOT_FOUND)
async def drop(session: Session, draft_id: UUID) -> Written[None]:
    return Written.of(await execute(session, DropDraft(draft_id=draft_id), actor=Actor.YOU))
