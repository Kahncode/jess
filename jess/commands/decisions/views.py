"""
Decision cards as the app reads them, the Inbox's groups, and why an answer is refused.

A card past its expiry reads as expired, and an expired approval or confirmation as a no, as soon as it is due: the
job that marks it (`decisions.expire`) may not have run yet.
"""

from collections.abc import Collection
from datetime import datetime, time, timedelta
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.beside import Beside
from jess.commands.decisions.templates import ANSWER, PAYLOAD, Answer, Payload, Template, expiry_answer
from jess.commands.layer import CommandError, NotFoundError
from jess.commands.settings import read_settings
from jess.db.models import Decision, Item


class DecisionState(StrEnum):
    OPEN = "open"
    ANSWERED = "answered"
    DISMISSED = "dismissed"
    EXPIRED = "expired"


class DecisionView(BaseModel):
    id: UUID
    kind: str
    # The matter the card is about, as its kind names it: "onboarding:you"
    matter_key: str
    payload: Payload
    # The item the card is about, if any
    item_id: UUID | None
    decide_by: datetime | None
    # Past it, the card is closed: an approval or a confirmation then counts as no
    expires_at: datetime | None
    state: DecisionState
    answer: Answer | None
    answered_at: datetime | None
    # An answer names the version it answers: one to a card that changed since is refused
    version: int
    created_at: datetime
    # What the Inbox shows beside it, for the kinds that have one; read with the Inbox only
    beside: Beside | None = None


class Answered(BaseModel):
    """
    The card as the answer left it, and the line that says what happened, which Undo goes with.

    Still open when the answer came too late: it then shows what can be answered now.
    """

    card: DecisionView
    summary: str
    # What leaves Jess waits this many seconds after your yes, while Undo takes it back; 0: nothing waits
    held_s: int = 0
    # The chat the answer opened, to go on in
    chat_id: UUID | None = None


class Inbox(BaseModel):
    """The open cards by when they are needed, in the user's home time zone; the soonest first."""

    today: list[DecisionView]
    this_week: list[DecisionView]
    no_rush: list[DecisionView]


class DecisionNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such decision")


type StaleReason = Literal["changed", "expired", "answered", "dismissed"]
_STALE = {
    "changed": "This card changed since you saw it",
    "expired": "This card expired",
    "answered": "This card was answered already",
    "dismissed": "This card was dismissed",
}


class StaleDecisionError(CommandError):
    """An answer to a card that changed, expired or was closed: nothing was done. `current` is the card now."""

    code = "stale_decision"

    def __init__(self, reason: StaleReason, current: DecisionView) -> None:
        super().__init__(_STALE[reason])
        self.reason, self.current = reason, current

    def details(self) -> dict[str, Any]:
        return {"reason": self.reason, "current": self.current.model_dump(mode="json")}


class StandingDecisionError(CommandError):
    """An answer to a card that only what it is about closes, or its dismissal."""

    code = "standing_decision"

    def __init__(self) -> None:
        super().__init__("This card stays until what it asks for is done")


class InvalidAnswerError(CommandError):
    status = 422
    code = "invalid_answer"


async def database_now(session: AsyncSession) -> datetime:
    return (await session.execute(select(func.now()))).scalar_one()


def is_due(row: Decision, now: datetime) -> bool:
    """Open, and past its expiry: it counts as expired, whether or not it was marked yet."""
    return row.state == DecisionState.OPEN and row.expires_at is not None and row.expires_at <= now


def card_view(row: Decision, now: datetime) -> DecisionView:
    state, answer = DecisionState(row.state), ANSWER.validate_python(row.answer) if row.answer else None
    if is_due(row, now):
        state, answer = DecisionState.EXPIRED, expiry_answer(Template(row.template))
    return DecisionView(
        id=row.id,
        kind=row.kind,
        matter_key=row.matter_key,
        payload=PAYLOAD.validate_python(row.payload),
        item_id=row.item_id,
        decide_by=row.decide_by,
        expires_at=row.expires_at,
        state=state,
        answer=answer,
        answered_at=row.answered_at,
        version=row.version,
        created_at=row.created_at,
    )


async def get_decision(session: AsyncSession, decision_id: UUID, *, lock: bool = False) -> Decision:
    statement = select(Decision).where(Decision.id == decision_id)
    row = (await session.execute(statement.with_for_update() if lock else statement)).scalar_one_or_none()
    if row is None:
        raise DecisionNotFoundError
    return row


async def item_space(session: AsyncSession, item_id: UUID | None) -> UUID | None:
    """The space of the item a card is about: its change sets are tagged with it."""
    if item_id is None:
        return None
    return (await session.execute(select(Item.space_id).where(Item.id == item_id))).scalar_one_or_none()


async def read_decision(session: AsyncSession, decision_id: UUID) -> DecisionView:
    return card_view(await get_decision(session, decision_id), await database_now(session))


type Group = Literal["today", "this_week", "no_rush"]


def inbox_group(decide_by: datetime | None, now: datetime, zone: ZoneInfo) -> Group:
    """
    Due by the end of today or before, this week, or later or never, in the user's time zone.

    This week ends with Sunday, or with the third day after today when that is later (D210).
    """
    if decide_by is None:
        return "no_rush"
    today = now.astimezone(zone).date()
    if decide_by < datetime.combine(today + timedelta(days=1), time(), zone):
        return "today"
    if decide_by < datetime.combine(today + timedelta(days=max(7 - today.weekday(), 4)), time(), zone):
        return "this_week"
    return "no_rush"


async def read_inbox(session: AsyncSession, this_week: Collection[str] = ()) -> Inbox:
    """The open cards, by when they are needed; those of the `this_week` kinds, this week, after the others."""
    now = await database_now(session)
    zone = ZoneInfo((await read_settings(session)).home_time_zone or "UTC")
    statement = (
        select(Decision)
        .where(Decision.state == DecisionState.OPEN, func.coalesce(Decision.expires_at > now, True))
        .order_by(Decision.decide_by.asc().nulls_last(), Decision.created_at, Decision.id)
    )
    groups: dict[Group, list[DecisionView]] = {"today": [], "this_week": [], "no_rush": []}
    for row in (await session.execute(statement)).scalars():
        group = "this_week" if row.kind in this_week else inbox_group(row.decide_by, now, zone)
        groups[group].append(card_view(row, now))
    return Inbox(**groups)
