"""
The cards about what is off wait for you, and the times Jess set for them with them (tech §3.11).

Only the times a kind says are Jess's own (`DecisionKind.own_times`) move: to the end of the day you are back, so that the
return briefing comes first. A deadline of the world stays where it is: the card expires then, and an approval with it
counts as no.
"""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.decisions.expiry import expire_decision
from jess.commands.decisions.kinds import KINDS
from jess.commands.decisions.views import DecisionState
from jess.commands.followers import follow_tables
from jess.commands.routines.hours import your_hours
from jess.commands.routines.returning import day_of, first_back
from jess.commands.routines.schedule import Follows, FollowsHours, YourHours
from jess.commands.series import clock
from jess.commands.time_off.about import About, about_of_cards
from jess.commands.time_off.away import Away
from jess.db.models import Decision
from jess.jobs import defer_at

_MORNING = FollowsHours(follows=Follows.FIRST_WINDOW)


def waited(by: datetime, about: About, away: Away, hours: YourHours) -> datetime:
    """Where a time Jess set goes: the same, unless it comes before you had a day back to answer."""
    for span in away.spans(about):
        back = first_back(hours, _MORNING, away, about, span.ends_at) or span.ends_at
        if span.starts_at <= by < (ends_at := day_of(back, hours).ends_at):
            by = ends_at
    return by


async def wait_while_off(session: AsyncSession, cards: Sequence[Decision]) -> None:
    """In a command, for cards that are open."""
    hours = await your_hours(session)
    away = hours.away
    if away is None or not away.periods:
        return
    about = await about_of_cards(session, cards)
    for card in cards:
        times = {name: getattr(card, name) for name in KINDS[card.kind].own_times}
        later = {name: waited(by, about[card.id], away, hours) for name, by in times.items() if by is not None}
        if later == {name: by for name, by in times.items() if by is not None}:
            continue
        await session.execute(update(Decision).where(Decision.id == card.id).values(**later))
        if expires_at := later.get("expires_at"):
            await defer_at(session, expires_at, expire_decision, decision_id=str(card.id))


async def _keep_waiting(session: AsyncSession) -> None:
    """Your time off changed, or its undo put the times back."""
    kinds = [name for name, kind in KINDS.items() if kind.own_times]
    row = Decision
    timed = or_(row.decide_by.is_not(None), row.expires_at.is_not(None))
    query = select(row).where(row.state == DecisionState.OPEN, row.kind.in_(kinds), timed).order_by(row.id)
    cards = (await session.execute(query.with_for_update().execution_options(populate_existing=True))).scalars().all()
    for card in cards:
        if card.expires_at is not None and card.expires_at <= clock.now():
            # Its job came while it had more time
            await defer_at(session, clock.now(), expire_decision, decision_id=str(card.id))
    await wait_while_off(session, cards)


follow_tables({"time_off"}, _keep_waiting)
