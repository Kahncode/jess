"""
The card at 80% of a limit, and at the limit (features §21): once each a month, with a higher limit one tap away.

A call that needs more than is left of a limit not yet reached has a card of its own, once a month too: the other two
speak of what was really spent, never of what calls under way may cost.

Raising it is a card's answer, so Jess never does it alone (D93).
"""

from datetime import datetime
from decimal import ROUND_CEILING, Decimal
from typing import Any, Self
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.costs.limits import (
    CARD,
    Amount,
    Level,
    Limit,
    SetLimit,
    Target,
    all_limits,
    dollars,
    level_of,
    limit_names,
    matter,
    month_start,
    next_month,
    used_since,
)
from jess.commands.decisions.kinds import AnyAnswer, DecisionKind, register_kind
from jess.commands.decisions.raising import RaiseDecision
from jess.commands.decisions.templates import ChooseAnswer, ChoosePayload, Option, Template
from jess.commands.decisions.views import DecisionView
from jess.commands.layer import Actor, Command, Done, NotFoundError, execute
from jess.commands.runs.cards import as_markdown
from jess.db.models import Decision

RAISE, KEEP = "raise", "keep"
_MOST = Decimal(100_000)
_HALF_MORE = Decimal("1.5")
_NO_ROOM = "no_room"


class NoSuchCardError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("This card isn't about a cost limit")


class _Offered(BaseModel):
    """What a card keeps: the limit it is about, and what Raise makes it."""

    target: Target
    raised: Amount


class RaiseLimit(Command[None]):
    """Raise a limit to what its card offered."""

    command = "costs.raise_limit"
    decision_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        card = await session.get(Decision, self.decision_id)
        if card is None or card.kind != CARD or card.about is None:
            raise NoSuchCardError
        offered = _Offered.model_validate(card.about)
        return await SetLimit(target=offered.target, amount=offered.raised).apply(session)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        await warn(session, (await all_limits(session))[0], await month_start(session), stopped=True)
        cards = select(Decision.id).where(Decision.kind == CARD).order_by(Decision.id.desc()).limit(1)
        return cls(decision_id=(await session.execute(cards)).scalar_one())


class CostLimitNear(DecisionKind):
    name = CARD
    template = Template.CHOOSE
    this_week = True
    undated = "The limit holds by itself, and what you type is still answered"

    def command(self, card: DecisionView, answer: AnyAnswer) -> Command[Any] | None:
        raises = isinstance(answer, ChooseAnswer) and answer.option == RAISE
        return RaiseLimit(decision_id=card.id) if raises else None


register_kind(CostLimitNear())


def raised(amount: Decimal) -> Decimal:
    """Half more, in whole dollars."""
    more = max(amount * _HALF_MORE, amount + 1).to_integral_value(ROUND_CEILING)
    return min(more, _MOST)


async def warn(session: AsyncSession, limit: Limit, since: datetime, *, stopped: bool = False) -> None:
    """Raise the limit's card if it is near or reached, once for each. `stopped`: a background call had no room."""
    level = level_of(await used_since(session, limit.target, since, settled=True), limit.amount)
    no_room = stopped and level is not Level.REACHED
    if level is Level.OK and not no_room:
        return
    more, most = raised(limit.amount), dollars(limit.amount)
    for_what = "" if limit.target.everything else f" for {await limit_names(session, limit.target)}"
    key, state = f"{matter(limit.target)}:{since:%Y-%m}", level.value
    if no_room:
        # A matter of its own, so neither card takes the other's place or keeps it from being raised
        key, state = f"{key}:{_NO_ROOM}", _NO_ROOM
        title = f"I skipped something: too little is left of this month's ${most}{for_what}"
        line = "It could have cost more than what is left. What still fits goes on."
    elif level is Level.REACHED:
        title, line = f"This month's ${most}{for_what} is used", "What I do by myself has stopped until next month"
        line += ". I still answer what you type."
    else:
        title, line = f"Over 80% of this month's ${most}{for_what} is used", "At the limit, what I do by myself stops."
    options = [Option(key=RAISE, label=f"Raise to ${dollars(more)}"), Option(key=KEEP, label=f"Keep ${most}")]
    card = RaiseDecision(
        kind=CostLimitNear.name,
        matter_key=key,
        material=f"{state}:{limit.amount}",
        payload=ChoosePayload(title=title[:200], line=as_markdown(line), options=options),
        about=_Offered(target=limit.target, raised=more).model_dump(mode="json"),
        expires_at=next_month(since),
    )
    await execute(session, card, actor=Actor.JESS)
