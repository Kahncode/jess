"""`/api/mail`: what the sorting of new mail did, with your corrections (features §14, D144), and changes to Jess's drafts."""

from http import HTTPStatus
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel, ConfigDict

from jess.api.dependencies import Session
from jess.api.guard import unlogged
from jess.api.written import Written
from jess.chat.instead import change_in, change_message
from jess.chat.sending import Words
from jess.chat.turns import Turns
from jess.commands import Actor, execute
from jess.commands.mail.showing import EmailShown, show_email
from jess.commands.mail_sorting.learning import CorrectSorting
from jess.commands.mail_sorting.letting_in import ReadEmailAnyway
from jess.commands.mail_sorting.views import MOST_LISTED, SortedEmailView, list_sorted
from jess.commands.secrets.client import SecretsClient

router = APIRouter(prefix="/mail", tags=["mail"])
_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.NOT_FOUND: {"description": "No such email among those Jess sorted, or held back"},
    HTTPStatus.CONFLICT: {"description": "`not_sorted`: Jess hasn't read this email"},
}


class Correction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # "It matters", or "It doesn't matter"
    matters: bool


class TextChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # As you say it: "Shorter, and Thursday instead"
    change: Words


class ChangeAsked(BaseModel):
    """The chat your words are in, which shows the draft once it is changed."""

    chat_id: UUID


@router.get(
    "/emails/{email_id}",
    responses={
        HTTPStatus.NOT_FOUND: {"description": "No such email, or it is gone from the mailbox"},
        HTTPStatus.CONFLICT: {"description": "`mail_unread`: the mailbox can't be read now"},
    },
)
@unlogged
async def read_one(request: Request, session: Session, email_id: UUID) -> EmailShown:
    """One email, read from the mailbox now."""
    client: SecretsClient = request.app.state.secrets
    return await show_email(session, client, email_id)


@router.get("/sorted")
async def read_sorted(
    session: Session,
    before: Annotated[UUID | None, Query(description="The last email of the page before")] = None,
    limit: Annotated[int, Query(ge=1, le=MOST_LISTED)] = 50,
) -> list[SortedEmailView]:
    """Each email Jess sorted, the newest first, with what came of it."""
    return await list_sorted(session, before, limit)


@router.put("/sorted/{email_id}/correction", responses=_REFUSED)
async def correct(session: Session, email_id: UUID, body: Correction) -> Written[None]:
    """Whether it matters. The next emails like it are sorted with this in mind."""
    command = CorrectSorting(email_id=email_id, matters=body.matters)
    return Written.of(await execute(session, command, actor=Actor.YOU))


@router.post("/sorted/{email_id}/read-anyway", responses=_REFUSED)
async def read_anyway(session: Session, email_id: UUID) -> Written[None]:
    """Let Jess read one that seemed to give it orders. It is sorted within a quarter of an hour."""
    return Written.of(await execute(session, ReadEmailAnyway(email_id=email_id), actor=Actor.YOU))


@router.post("/drafts/{draft_id}/change", responses={HTTPStatus.NOT_FOUND: {"description": "No such draft"}})
@unlogged
async def change_draft(request: Request, session: Session, draft_id: UUID, body: TextChange) -> ChangeAsked:
    """What you want changed in a draft, from its card: Jess writes the same draft again, and nothing is sent by this."""
    chat_id, run_id = await change_in(session, draft_id, body.change)
    turns: Turns = request.app.state.turns
    await turns.start_after(session, run_id)
    return ChangeAsked(chat_id=chat_id)


@router.post("/messages/{decision_id}/change", responses={HTTPStatus.NOT_FOUND: {"description": "No such message"}})
@unlogged
async def change_handed_over(request: Request, session: Session, decision_id: UUID, body: TextChange) -> ChangeAsked:
    """The same for a message you send yourself, by its open card."""
    chat_id, run_id = await change_message(session, decision_id, body.change)
    turns: Turns = request.app.state.turns
    await turns.start_after(session, run_id)
    return ChangeAsked(chat_id=chat_id)
