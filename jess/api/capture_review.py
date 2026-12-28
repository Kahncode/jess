"""
`/api/captures/{id}/review`: what one capture became, and what you do about it (features §5).

Its questions are cards: answer them, or leave them for later, at `/api/decisions`.
"""

from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from jess.api.dependencies import Session
from jess.api.guard import unlogged
from jess.api.items import REFUSED
from jess.api.written import Written
from jess.commands import Actor, execute
from jess.commands.captures.asking import ThingNotFoundError, things_of
from jess.commands.captures.proposing import AcceptThings, ChangeThing, SkipThings
from jess.commands.captures.reading import Changes
from jess.commands.captures.review import ReviewView, read_review, undo_sorting
from jess.commands.layer import Executed
from jess.commands.secrets.client import SecretsClient
from jess.db.models import ChangeSet

router = APIRouter(prefix="/captures", tags=["captures"])


class SomeThings(BaseModel):
    # None: everything still proposed
    thing_ids: Annotated[tuple[UUID, ...], Field(min_length=1, max_length=100)] | None = None


class Accepted(SomeThings):
    # Left out in the same change: one undo takes both back
    skipped_ids: Annotated[tuple[UUID, ...], Field(max_length=100)] = ()


async def _reviewed(session: Session, capture_id: UUID, done: Executed[None]) -> Written[ReviewView]:
    review = await read_review(session, capture_id)
    return Written(change_set_id=done.change_set_id, summary=done.summary, value=review)


@router.get("/{capture_id}/review", responses=REFUSED)
@unlogged
async def get_review(session: Session, capture_id: UUID) -> ReviewView:
    """What was added, matched, asked and proposed, in the order it was said. Empty until it is sorted."""
    return await read_review(session, capture_id)


@router.post("/{capture_id}/accept", responses=REFUSED)
@unlogged
async def accept(session: Session, capture_id: UUID, body: Accepted) -> Written[ReviewView]:
    """Add what is proposed. Refused with 409 `not_proposed` when one of them isn't any more."""
    command = AcceptThings(capture_id=capture_id, thing_ids=body.thing_ids, skipped_ids=body.skipped_ids)
    return await _reviewed(session, capture_id, await execute(session, command, actor=Actor.YOU))


@router.post("/{capture_id}/skip", responses=REFUSED)
@unlogged
async def skip(session: Session, capture_id: UUID, body: SomeThings) -> Written[ReviewView]:
    """Leave out what is proposed. Refused with 409 `not_proposed` when one of them isn't any more."""
    command = SkipThings(capture_id=capture_id, thing_ids=body.thing_ids)
    return await _reviewed(session, capture_id, await execute(session, command, actor=Actor.YOU))


@router.patch("/{capture_id}/things/{thing_id}", responses=REFUSED)
@unlogged
async def change(session: Session, capture_id: UUID, thing_id: UUID, body: Changes) -> Written[ReviewView]:
    """
    Change how one thing was read, the fields given alone: a question about it is settled by it.

    `same_as` given as null, of one that was there already, adds it as another.
    """
    if thing_id not in {each.id for each in await things_of(session, capture_id)}:
        raise ThingNotFoundError
    command = ChangeThing(thing_id=thing_id, changes=body)
    return await _reviewed(session, capture_id, await execute(session, command, actor=Actor.YOU))


@router.post("/{capture_id}/undo", responses=REFUSED)
@unlogged
async def undo_all(request: Request, session: Session, capture_id: UUID) -> Written[ReviewView]:
    """
    Take back all that sorting it did, and nothing else. It is `undone`: `try` sorts it again.

    Refused as an undo in Activity: 409 `changed_since`, naming what you changed of it, or `not_sorted`.
    """
    client: SecretsClient = request.app.state.secrets
    undone = await undo_sorting(session, client, capture_id, datetime.now(UTC))
    summary = (await session.execute(select(ChangeSet.summary).where(ChangeSet.id == undone))).scalar_one()
    done = Executed(change_set_id=undone, value=None, summary=summary)
    return await _reviewed(session, capture_id, done)
