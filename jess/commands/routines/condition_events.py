"""A condition that starts a routine (tech §3.3, §3.13): the check a reminder waits with, run again and again."""

import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.conditions.event_state import event_state
from jess.commands.conditions.event_words import said_event
from jess.commands.conditions.mail_state import thread_state
from jess.commands.conditions.registry import run_check
from jess.commands.conditions.setting import condition_values
from jess.commands.conditions.specs import EventEnds, ItemStatusIs, ReplyArrives
from jess.commands.conditions.words import status_word
from jess.commands.injection.origins import outside_items
from jess.commands.layer import NotFoundError
from jess.commands.routines.events import Happened
from jess.commands.routines.kinds import PartRow, RowLink
from jess.commands.routines.schedule import ConditionMet
from jess.db.item_models import Item
from jess.db.reminder_models import Condition
from jess.db.user import require_user


@dataclass(frozen=True)
class Looked:
    state: str | None
    happened: Happened | None


async def look(session: AsyncSession, event: ConditionMet, saved: str | None, now: datetime, *, first: bool) -> Looked:
    """`first`: how it is now, which starts nothing. What it names is gone: it never comes true."""
    try:
        values = await condition_values(session, event.condition)
    except NotFoundError:
        return Looked(saved, None)
    ids = {"id": uuid.uuid7(), "user_id": await require_user(session), "kind": event.condition.kind}
    # Never kept: its state is the routine's
    checked = await run_check(session, Condition(**ids, **values, created_at=now), saved, now)
    if first or not checked.fire or checked.state == saved:
        return Looked(checked.state, None)
    return Looked(checked.state, Happened(f"condition:{uuid.uuid7()}", await _row(session, event, checked.state)))


async def _row(session: AsyncSession, event: ConditionMet, state: str | None) -> PartRow:
    condition = event.condition
    if isinstance(condition, ItemStatusIs):
        query = select(Item.title, Item.status).where(Item.id == condition.item_id)
        title, status = (await session.execute(query)).one()
        untrusted = bool(await outside_items(session, [condition.item_id]))
        link = RowLink(to="item", id=str(condition.item_id))
        return PartRow(text=f"{title} is {status_word(status)}", untrusted=untrusted, link=link)
    if isinstance(condition, ReplyArrives):
        subject = thread.subject if (thread := thread_state(state)) else ""
        return PartRow(text=f"Someone answered: {subject}", untrusted=True)
    seen = event_state(state)
    news = "ended" if isinstance(condition, EventEnds) else "changed"
    link = RowLink(to="event", id=str(condition.event_id))
    return PartRow(text=f"{said_event(seen)} {news}", untrusted=seen is None or seen.untrusted, link=link)
