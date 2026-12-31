"""`/api/notifications`: what interrupted you or didn't, and why; and "Less of this" (tech §3.12). Nothing here sends."""

from http import HTTPStatus
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import AwareDatetime, BaseModel, Field

from jess.api.dependencies import Session
from jess.api.written import Written
from jess.commands import Actor, execute
from jess.commands.notifications.less import MOST_TOGETHER, LessView, SayLess, TellAgain, list_less
from jess.commands.notifications.quiet import quiet_times
from jess.commands.notifications.read import NotificationView, list_notifications
from jess.commands.routines.hours import your_hours
from jess.commands.series import clock

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("")
async def get_notifications(
    session: Session,
    before: UUID | None = None,
    decision_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[NotificationView]:
    """
    The newest first, sent, held, refused or settled, each with why.

    `before`: the last one of the page you have. `decision_id`: those of that card.
    """
    return await list_notifications(session, before=before, decision_id=decision_id, limit=limit)


class QuietTime(BaseModel):
    starts_at: AwareDatetime
    ends_at: AwareDatetime


@router.get("/quiet")
async def get_quiet_hours(session: Session) -> list[QuietTime]:
    """The quiet hours of the week from now, as your windows leave them, where you are. None when you have no windows."""
    times = quiet_times(await your_hours(session), clock.now())
    return [QuietTime(starts_at=each.starts_at, ends_at=each.ends_at) for each in times]


class LessOf(BaseModel):
    # Those one notification told you of
    notifications: Annotated[tuple[UUID, ...], Field(min_length=1, max_length=MOST_TOGETHER)]


@router.get("/less")
async def get_less(session: Session) -> list[LessView]:
    """What waits for your next check-in since you said "Less of this", the newest first."""
    return await list_less(session)


@router.post(
    "/less",
    responses={
        HTTPStatus.NOT_FOUND: {"description": "No such notification"},
        HTTPStatus.CONFLICT: {"description": "`less_not_offered`: on a reminder or a check-in"},
    },
)
async def less_of_this(session: Session, body: LessOf) -> Written[str]:
    """The value: what to say back, with the check-in it waits for."""
    return Written.of(await execute(session, SayLess(notification_ids=body.notifications), actor=Actor.YOU))


@router.delete("/less/{less_id}", responses={HTTPStatus.NOT_FOUND: {"description": "You are told of it already"}})
async def tell_again(session: Session, less_id: UUID) -> Written[None]:
    return Written.of(await execute(session, TellAgain(less_id=less_id), actor=Actor.YOU))
