"""
`/api/backups/going-back`: going back to a time, or undoing it, confirmed with any of your passkeys (tech §2.8, D175).

Once the answer holds, `secrets` writes the approval where the host updater takes it from. The updater then stops Jess,
and what it did shows in `GET /api/backups`.
"""

from http import HTTPStatus
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel

from jess.access.confirming import PasskeyRefusedError, confirmed
from jess.access.passkeys import Purpose, RelyingParty, request_options
from jess.api.dependencies import Session
from jess.api.written import Written
from jess.commands.backups.going_back import check_change
from jess.commands.backups.read import earliest_moment
from jess.commands.secrets.client import SecretsClient
from jess.db.pause import refuse_while_read_only
from shared.approval_contract import Approve, Change

router = APIRouter(prefix="/backups/going-back", tags=["backups"])
_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.CONFLICT: {"description": "`nothing_to_undo`"},
    HTTPStatus.UNPROCESSABLE_CONTENT: {"description": "`no_such_moment`: no backup goes back to then"},
    HTTPStatus.SERVICE_UNAVAILABLE: {"description": "The vault doesn't answer, or can't be opened"},
}


class Question(BaseModel):
    """What the browser passes to `navigator.credentials.get()`, as JSON."""

    id: UUID
    options: dict[str, Any]


class QuestionAnswer(BaseModel):
    # The browser's `PublicKeyCredential`, as JSON
    credential: dict[str, Any]


@router.post("", responses=_REFUSED)
async def ask(request: Request, session: Session, body: Change) -> Written[Question]:
    """What your passkey is asked to confirm: the options for `navigator.credentials.get()`, for this change alone."""
    await refuse_while_read_only(session)
    settings = request.app.state.settings
    await check_change(session, body, await earliest_moment(session, settings.backups, request.app.state.secrets))
    asked = await request_options(session, RelyingParty.of(settings.web), Purpose.GOING_BACK, change=body)
    return Written(change_set_id=None, value=Question(id=asked.challenge_id, options=asked.options))


@router.post(
    "/{question_id}",
    responses={HTTPStatus.FORBIDDEN: {"description": "`passkey_refused`: nothing changed"}},
    status_code=HTTPStatus.ACCEPTED,
)
async def confirm(request: Request, session: Session, question_id: UUID, body: QuestionAnswer) -> Written[None]:
    """The passkey's answer. Once it holds, Jess stops within a minute and comes back as it was then."""
    await refuse_while_read_only(session)
    state = request.app.state
    rp = RelyingParty.of(state.settings.web)
    asked = await confirmed(
        state.database, session, rp, Purpose.GOING_BACK, challenge_id=question_id, credential=body.credential
    )
    if asked.change is None:
        raise PasskeyRefusedError
    client: SecretsClient = state.secrets
    await client.approve(Approve(id=question_id, change=asked.change))
    return Written(change_set_id=None, value=None)
