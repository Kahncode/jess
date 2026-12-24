"""
`/api/backups/going-back`: going back to a time, or undoing it, confirmed with a passkey (tech §2.8, D76).

Jess only carries the question to the browser and the answer to `secrets`, which checks it. The host updater then stops
Jess, and what it did shows in `GET /api/backups`.
"""

from http import HTTPStatus
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Request

from jess.api.dependencies import Session
from jess.api.written import Written
from jess.commands.backups.going_back import approval_for
from jess.commands.backups.read import earliest_moment
from jess.commands.secrets.client import SecretsClient
from jess.db.pause import refuse_while_read_only
from shared.approval_contract import Change, PasskeyAnswer, Question

router = APIRouter(prefix="/backups/going-back", tags=["backups"])
_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.CONFLICT: {"description": "`no_confirming_passkey`, or `nothing_to_undo`"},
    HTTPStatus.UNPROCESSABLE_CONTENT: {"description": "`no_such_moment`: no backup goes back to then"},
    HTTPStatus.SERVICE_UNAVAILABLE: {"description": "The vault doesn't answer, or can't be opened"},
}


@router.post("", responses=_REFUSED)
async def ask(request: Request, session: Session, body: Change) -> Written[Question]:
    """What your passkey is asked to confirm: the options for `navigator.credentials.get()`, for this change alone."""
    await refuse_while_read_only(session)
    client: SecretsClient = request.app.state.secrets
    earliest = await earliest_moment(session, request.app.state.settings.backups, client)
    question = await client.ask_approval(await approval_for(session, body, earliest))
    return Written(change_set_id=None, value=question)


@router.post(
    "/{question_id}",
    responses={HTTPStatus.FORBIDDEN: {"description": "`passkey_refused`: nothing changed"}},
    status_code=HTTPStatus.ACCEPTED,
)
async def confirm(request: Request, session: Session, question_id: UUID, body: PasskeyAnswer) -> Written[None]:
    """The passkey's answer. Once it holds, Jess stops within a minute and comes back as it was then."""
    await refuse_while_read_only(session)
    client: SecretsClient = request.app.state.secrets
    await client.answer_approval(question_id, body.credential)
    return Written(change_set_id=None, value=None)
