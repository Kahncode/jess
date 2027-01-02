"""
`/api/coaching`: your answer to what the coaching asks (features §10, tech §3.13).

The question is in what its part showed, at `/api/reviews` and `/api/routines/{id}/runs`.
"""

from http import HTTPStatus
from typing import Any
from uuid import UUID

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from jess.api.dependencies import Session
from jess.api.written import Written
from jess.commands import Actor, execute
from jess.commands.coaching.questions import AnswerCoaching

router = APIRouter(prefix="/coaching", tags=["coaching"])
_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.NOT_FOUND: {"description": "No such question"},
    HTTPStatus.CONFLICT: {"description": "Refused: `answered_already`, `week_over`, `closed`"},
}


class CoachingAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Yes: what the question says is done, for its week alone. Undo takes both back
    yes: bool


@router.post("/questions/{question_id}", responses=_REFUSED)
async def post_answer(session: Session, question_id: UUID, body: CoachingAnswer) -> Written[None]:
    return Written.of(await execute(session, AnswerCoaching(question_id=question_id, yes=body.yes), actor=Actor.YOU))
