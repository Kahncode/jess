"""`/api/mail`: what the sorting of new mail did with each email, and your corrections (features §14, D144), with undo."""

from http import HTTPStatus
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel, ConfigDict

from jess.api.dependencies import Session
from jess.api.written import Written
from jess.commands import Actor, execute
from jess.commands.mail_sorting.learning import CorrectSorting
from jess.commands.mail_sorting.letting_in import ReadEmailAnyway
from jess.commands.mail_sorting.views import MOST_LISTED, SortedEmailView, list_sorted

router = APIRouter(prefix="/mail", tags=["mail"])
_REFUSED: dict[int | str, dict[str, Any]] = {
    HTTPStatus.NOT_FOUND: {"description": "No such email among those Jess sorted, or held back"},
    HTTPStatus.CONFLICT: {"description": "`not_sorted`: Jess hasn't read this email"},
}


class Correction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # "It matters", or "It doesn't matter"
    matters: bool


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
