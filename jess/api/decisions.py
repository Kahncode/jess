"""
`/api/decisions`: the Inbox's open cards, one card, and answering or dismissing it (features §9b, tech §1.16).

Each answer is its own POST, with the card's version and an idempotency key. A card that changed, expired or was
closed since refuses it with 409 `stale_decision`, the `reason` and the `current` card. Undo is the change set's
(`POST /api/activity/{change_set_id}/undo`): it undoes what the answer did and reopens the card.
"""

from http import HTTPStatus
from typing import Any
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel

from jess.api.dependencies import Session
from jess.api.written import Written
from jess.commands import Actor, execute
from jess.commands.decisions.answering import AnswerDecision, Answered, DismissDecision, Version
from jess.commands.decisions.inbox import read_inbox_beside
from jess.commands.decisions.templates import Answer
from jess.commands.decisions.views import DecisionView, Inbox, read_decision

router = APIRouter(prefix="/decisions", tags=["decisions"])
_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.NOT_FOUND: {"description": "No such decision"},
    HTTPStatus.CONFLICT: {
        "description": "Refused: `stale_decision` with its `reason` and the `current` card, or `standing_decision`"
    },
    HTTPStatus.UNPROCESSABLE_CONTENT: {"description": "The answer doesn't fit the card"},
}


class AnswerIn(BaseModel):
    # The version of the card answered
    version: Version
    answer: Answer


class DismissIn(BaseModel):
    version: Version


@router.get("")
async def get_inbox(session: Session) -> Inbox:
    """The open cards, each with what the Inbox shows beside it (`beside`), for the kinds that have one."""
    return await read_inbox_beside(session)


@router.get("/{decision_id}", responses={HTTPStatus.NOT_FOUND: {"description": "No such decision"}})
async def get_decision(session: Session, decision_id: UUID) -> DecisionView:
    return await read_decision(session, decision_id)


@router.post("/{decision_id}/answer", responses=_REFUSED)
async def answer_decision(session: Session, decision_id: UUID, body: AnswerIn) -> Written[Answered]:
    command = AnswerDecision(decision_id=decision_id, version=body.version, answer=body.answer)
    done = await execute(session, command, actor=Actor.YOU)
    return Written.of(done)


@router.post("/{decision_id}/dismiss", responses=_REFUSED)
async def dismiss_decision(session: Session, decision_id: UUID, body: DismissIn) -> Written[DecisionView]:
    done = await execute(session, DismissDecision(decision_id=decision_id, version=body.version), actor=Actor.YOU)
    return Written.of(done)
