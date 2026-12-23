"""
Writing a condition, in the change set of the command that sets it (a reminder, a follow-up), and its first state.

A condition that would fire at once is refused: "Book the room is done already". So is a deadline, or a moment, that
has passed.
"""

import uuid
from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.conditions import checks  # noqa: F401 - the checks a condition runs
from jess.commands.conditions.registry import run_check
from jess.commands.conditions.specs import ItemStatusIs, OnCondition
from jess.commands.conditions.words import moment, waits_for
from jess.commands.items.common import get_item
from jess.commands.layer import CommandError
from jess.commands.series import clock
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


async def refuse_past(session: AsyncSession, at: datetime) -> None:
    if at <= clock.now():
        raise InThePastError(await moment(session, at))


async def add_condition(session: AsyncSession, on: OnCondition) -> UUID:
    """Write the condition and its first state. Return its id."""
    await refuse_past(session, on.deadline)
    spec, values = on.condition, {}
    if isinstance(spec, ItemStatusIs):
        await get_item(session, spec.item_id)
        values = {"item_id": spec.item_id, "status": spec.status}
    else:
        await refuse_past(session, spec.at)
        values = {"at": spec.at}
    condition_id, user_id = uuid.uuid7(), await require_user(session)
    values |= {"id": condition_id, "user_id": user_id, "kind": spec.kind, "deadline": on.deadline}
    await session.execute(insert(Condition).values(**values))
    condition = (await session.execute(select(Condition).where(Condition.id == condition_id))).scalar_one()
    now = clock.now()
    first = await run_check(session, condition, None, now)
    if first.fire:
        raise ConditionMetError(await waits_for(session, condition))
    state = {"condition_id": condition_id, "user_id": user_id, "state": first.state, "checked_at": now}
    await session.execute(insert(ConditionState).values(**state))
    return condition_id


async def remove_condition(session: AsyncSession, condition_id: UUID) -> None:
    """Remove a condition no longer used: its wake and its state go with it."""
    await session.execute(delete(Condition).where(Condition.id == condition_id))
