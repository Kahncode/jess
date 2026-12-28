"""`/api/notifications`: what interrupted you or didn't, and why; and "Less of this" (tech §3.12). Nothing here sends."""

from http import HTTPStatus
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query

from jess.api.dependencies import Session
from jess.api.written import Written
from jess.commands import Actor, execute
from jess.commands.notifications.less import LessView, SayLess, TellAgain, list_less
from jess.commands.notifications.read import NotificationView, list_notifications

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("")
async def get_notifications(
    session: Session, before: UUID | None = None, limit: Annotated[int, Query(ge=1, le=100)] = 50
) -> list[NotificationView]:
    """The newest first; `before`: the last one of the page you have. Sent, held, refused or settled, each with why."""
    return await list_notifications(session, before=before, limit=limit)


@router.get("/less")
async def get_less(session: Session) -> list[LessView]:
    """What waits for your next check-in since you said "Less of this", the newest first."""
    return await list_less(session)


@router.post(
    "/{notification_id}/less",
    responses={
        HTTPStatus.NOT_FOUND: {"description": "No such notification"},
        HTTPStatus.CONFLICT: {"description": "`less_not_offered`: on a reminder or a check-in"},
    },
)
async def less_of_this(session: Session, notification_id: UUID) -> Written[None]:
    return Written.of(await execute(session, SayLess(notification_id=notification_id), actor=Actor.YOU))


@router.delete("/less/{less_id}", responses={HTTPStatus.NOT_FOUND: {"description": "You are told of it already"}})
async def tell_again(session: Session, less_id: UUID) -> Written[None]:
    return Written.of(await execute(session, TellAgain(less_id=less_id), actor=Actor.YOU))
