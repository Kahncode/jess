"""`/api/imports`: going through an import, and your answers about each part of it (features §4b)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from jess.api.dependencies import Session
from jess.api.guard import unlogged
from jess.api.items import REFUSED
from jess.api.written import Written
from jess.commands import Actor, execute
from jess.commands.importing.answering import AnswerQuestion, SkipThing
from jess.commands.importing.proposing import part_of_question, part_of_thing
from jess.commands.importing.starting import GoingTo, go_as_asked
from jess.commands.importing.views import ImportPartDetail, ImportPartView, list_parts, read_part
from jess.commands.imports.views import ImportView, read_import
from jess.commands.secrets.client import SecretsClient

router = APIRouter(prefix="/imports", tags=["imports"])


class GoAsked(BaseModel):
    do: GoingTo


class ThingSkipped(BaseModel):
    skipped: bool


class ImportAnswer(BaseModel):
    # Its number, from 0
    option: Annotated[int, Field(ge=0)]


@router.post("/{import_id}/going", responses=REFUSED)
async def set_going(request: Request, session: Session, import_id: UUID, body: GoAsked) -> Written[ImportView]:
    """
    Start going through it, pause it, go on with it, or stop it for good.

    Refused with 409 `not_ready` before it is read, and with 409 `not_going` when there is nothing to pause, or it was
    stopped.
    """
    client: SecretsClient = request.app.state.secrets
    await go_as_asked(session, client, import_id, body.do)
    return Written(change_set_id=None, value=await read_import(session, import_id))


@router.get("/{import_id}/parts", responses=REFUSED)
@unlogged
async def get_parts(session: Session, import_id: UUID) -> list[ImportPartView]:
    """In the order they are gone through. Empty until it is grouped."""
    return await list_parts(session, import_id)


@router.get("/parts/{part_id}", responses=REFUSED)
@unlogged
async def get_part(session: Session, part_id: UUID) -> ImportPartDetail:
    """What each thing in it would become, what is left out and why, and its questions. Keep and Skip are its card's."""
    return await read_part(session, part_id)


@router.put("/things/{thing_id}/skipped", responses=REFUSED)
@unlogged
async def skip_thing(session: Session, thing_id: UUID, body: ThingSkipped) -> Written[ImportPartDetail]:
    """Leave it out of what Keep makes, or take it back. Refused with 409 `not_asked` once the part is answered."""
    done = await execute(session, SkipThing(thing_id=thing_id, skipped=body.skipped), actor=Actor.YOU)
    return Written.of(done).showing(await read_part(session, await part_of_thing(session, thing_id)))


@router.post("/questions/{question_id}/answer", responses=REFUSED)
@unlogged
async def answer(session: Session, question_id: UUID, body: ImportAnswer) -> Written[ImportPartDetail]:
    """What it changes is in the part at once. Refused with 409 `answered_already`: undo the first answer instead."""
    done = await execute(session, AnswerQuestion(question_id=question_id, option=body.option), actor=Actor.YOU)
    return Written.of(done).showing(await read_part(session, await part_of_question(session, question_id)))
