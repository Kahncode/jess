"""
Writing a condition, in the change set of the command that sets it (a reminder, a follow-up), and its first state.

A condition that would fire at once is refused: "Book the room is done already". So is a deadline, or a moment, that
has passed.
"""

import uuid
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.conditions import checks  # noqa: F401 - the checks a condition runs
from jess.commands.conditions.event_state import event_state
from jess.commands.conditions.event_words import said_news
from jess.commands.conditions.registry import run_check
from jess.commands.conditions.specs import (
    ConditionSpec,
    EventChanges,
    EventEnds,
    ItemStatusIs,
    OnCondition,
    ReplyArrives,
)
from jess.commands.conditions.words import moment, waits_for
from jess.commands.items.common import get_item
from jess.commands.layer import CommandError, NotFoundError
from jess.commands.series import clock
from jess.commands.zones import zone_or_utc
from jess.db.calendar_models import CalendarEventRow
from jess.db.connection_models import CalendarRow, Connection
from jess.db.mail_models import EmailRow
from jess.db.reminder_models import Condition, ConditionState
from jess.db.user import require_user


class InThePastError(CommandError):
    code = "in_the_past"

    def __init__(self, when: str) -> None:
        super().__init__(f"{when[0].upper()}{when[1:]} has passed")


class ConditionMetError(CommandError):
    code = "condition_met"

    def __init__(self, what: str) -> None:
        super().__init__(f"{what[0].upper()}{what[1:]} already")


class EventNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such event in your calendars")


class ThreadNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such thread in your mail")


async def refuse_past(session: AsyncSession, at: datetime) -> None:
    if at <= clock.now():
        raise InThePastError(await moment(session, at))


async def add_condition(session: AsyncSession, on: OnCondition) -> UUID:
    """Write the condition and its first state. Return its id."""
    await refuse_past(session, on.deadline)
    values = await condition_values(session, on.condition)
    condition_id, user_id = uuid.uuid7(), await require_user(session)
    values |= {"id": condition_id, "user_id": user_id, "kind": on.condition.kind, "deadline": on.deadline}
    await session.execute(insert(Condition).values(**values))
    condition = (await session.execute(select(Condition).where(Condition.id == condition_id))).scalar_one()
    now = clock.now()
    first = await run_check(session, condition, None, now)
    if first.fire:
        ended = event_state(first.state) if condition.event_id else None
        what = said_news(ended, await zone_or_utc(session), now) if ended else await waits_for(session, condition)
        raise ConditionMetError(what)
    state = {"condition_id": condition_id, "user_id": user_id, "state": first.state, "checked_at": now}
    await session.execute(insert(ConditionState).values(**state))
    return condition_id


async def condition_values(session: AsyncSession, spec: ConditionSpec) -> dict[str, Any]:
    """What its check reads of it. Refused when what it names isn't there, or its moment passed."""
    if isinstance(spec, ItemStatusIs):
        await get_item(session, spec.item_id)
        return {"item_id": spec.item_id, "status": spec.status}
    if isinstance(spec, EventEnds | EventChanges):
        return await _event(session, spec.event_id)
    if isinstance(spec, ReplyArrives):
        return await _thread(session, spec)
    await refuse_past(session, spec.at)
    return {"at": spec.at}


async def _event(session: AsyncSession, event_id: UUID) -> dict[str, Any]:
    """The event of the copy, by the provider's ids: its row goes when it is deleted, or its account removed."""
    query = (
        select(Connection.account_id, CalendarRow.external_id, CalendarEventRow.external_id)
        .select_from(CalendarEventRow)
        .join(CalendarRow, CalendarRow.id == CalendarEventRow.calendar_id)
        .join(Connection, Connection.id == CalendarRow.connection_id)
        .where(CalendarEventRow.id == event_id)
    )
    if (row := (await session.execute(query)).one_or_none()) is None:
        raise EventNotFoundError
    return dict(zip(("account_id", "calendar_id", "event_id"), row, strict=True))


async def _thread(session: AsyncSession, spec: ReplyArrives) -> dict[str, Any]:
    """By the account's own id, as an event is: it holds when the account is removed and added again."""
    query = select(Connection.account_id).join(EmailRow, EmailRow.connection_id == Connection.id)
    query = query.where(Connection.id == spec.connection_id, EmailRow.thread_id == spec.thread_id).limit(1)
    if (account_id := (await session.execute(query)).scalar_one_or_none()) is None:
        raise ThreadNotFoundError
    return {"account_id": account_id, "thread_id": spec.thread_id}


async def remove_condition(session: AsyncSession, condition_id: UUID) -> None:
    """Remove a condition no longer used: its wake and its state go with it."""
    await session.execute(delete(Condition).where(Condition.id == condition_id))
