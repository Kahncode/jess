"""
Checking conditions (tech §3.3): each one's wake is claimed at its next check, and queues `conditions.check`.

The claim moves the wake to the check after (`next_check`), so a check that breaks is tried again then. The check runs
in its job, and its state is saved, so an unchanged state never fires again, across restarts too. A condition fires
once: when its check says so, or once its deadline has come, whichever comes first, however late (condition checks
have no late limit, §3.4). Firing is a command (`conditions.fire`), whose change set is in Activity; its wake goes.
"""

from datetime import datetime, timedelta
from typing import Literal, Self
from uuid import UUID

from pydantic import AwareDatetime
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.conditions.pausing import ConditionNotFoundError, held
from jess.commands.conditions.registry import next_check, run_check
from jess.commands.conditions.words import came_true, moment
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.series import clock
from jess.db.reminder_models import Condition, ConditionState, Reminder
from jess.db.time_models import Wake
from jess.jobs import defer, job
from shared.core.logging import get_logger

type FiredBy = Literal["check", "deadline"]


async def _locked(session: AsyncSession, condition_id: UUID) -> Condition | None:
    query = select(Condition).where(Condition.id == condition_id).with_for_update()
    return (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()


async def _space(session: AsyncSession, condition_id: UUID) -> UUID | None:
    from jess.commands.decisions.views import item_space  # noqa: PLC0415 - decisions import items

    query = select(Reminder.item_id).where(Reminder.condition_id == condition_id)
    return await item_space(session, (await session.execute(query)).scalar_one_or_none())


class FireCondition(Command[None]):
    """The condition came true, or its deadline came: it fires, once, and is checked no more."""

    command = "conditions.fire"
    condition_id: UUID
    by: FiredBy

    async def apply(self, session: AsyncSession) -> Done[None]:
        condition = await _locked(session, self.condition_id)
        if condition is None:
            raise ConditionNotFoundError
        if condition.fired_at is not None:
            return Done("Fired already", None)
        now = clock.now()
        fired_for = condition.deadline if self.by == "deadline" else now
        statement = update(Condition).where(Condition.id == condition.id)
        await session.execute(statement.values(fired_at=now, fired_by=self.by, fired_for=fired_for))
        condition = await _locked(session, self.condition_id)
        assert condition is not None  # noqa: S101 - updated above
        return Done(await came_true(session, condition), None, space_id=await _space(session, condition.id))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.reminders.examples import example_on_condition  # noqa: PLC0415 - reminders set them

        reminder = await example_on_condition(session)
        assert reminder.condition is not None  # noqa: S101 - on a condition
        return cls(condition_id=reminder.condition.id, by="check")


class MoveDeadline(Command[None]):
    """Whoever is waited for says they are away: it waits until they are back."""

    command = "conditions.move_deadline"
    condition_id: UUID
    to: AwareDatetime

    async def apply(self, session: AsyncSession) -> Done[None]:
        condition = await _locked(session, self.condition_id)
        if condition is None:
            raise ConditionNotFoundError
        if condition.fired_at is not None:
            return Done("It came true already", None)
        await session.execute(update(Condition).where(Condition.id == condition.id).values(deadline=self.to))
        said = f"They are away, so I wait until {await moment(session, self.to)}"
        return Done(said, None, space_id=await _space(session, condition.id))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        fired = await FireCondition.example(session)
        return cls(condition_id=fired.condition_id, to=clock.now().replace(microsecond=0) + timedelta(days=30))


async def claim_conditions(session: AsyncSession, now: datetime, limit: int) -> int:
    """
    Claim the conditions due a check: each queues its check, and its wake moves to the next. Return how many.

    A paused one, or a follow-up's in a paused space, isn't checked: its wake only moves on.
    """
    statement = (
        select(Wake.id, Condition, held(now))
        .join(Condition, Condition.id == Wake.condition_id)
        .where(Wake.kind == "condition", Wake.run_id.is_(None), Wake.due_at <= now)
        .order_by(Wake.due_at)
        .limit(limit)
        .with_for_update(of=Wake, skip_locked=True)
    )
    due = (await session.execute(statement)).all()
    for wake_id, condition, paused in due:
        if not paused:  # a paused one is checked again only once its pause ends
            await defer(session, check_condition, condition_id=str(condition.id))
        await session.execute(update(Wake).where(Wake.id == wake_id).values(due_at=next_check(condition, now)))
    return len(due)


async def _check(session: AsyncSession, condition: Condition, now: datetime) -> bool:
    """Run the condition's check and keep its state. Whether it fires; a check that breaks doesn't."""
    saved = await session.get(ConditionState, condition.id, populate_existing=True)
    try:
        async with session.begin_nested():
            checked = await run_check(session, condition, saved.state if saved else None, now)
    except Exception as error:  # noqa: BLE001 - a broken check waits for its next time, and its deadline still holds
        get_logger().warning("A condition's check broke", kind=condition.kind, error=repr(error))
        return False
    values = {"condition_id": condition.id, "user_id": condition.user_id, "state": checked.state, "checked_at": now}
    statement = insert(ConditionState).values(**values)
    excluded = statement.excluded
    await session.execute(
        statement.on_conflict_do_update(
            index_elements=[ConditionState.condition_id],
            set_={"state": excluded.state, "checked_at": excluded.checked_at},
        )
    )
    if checked.deadline is not None and not checked.fire and checked.deadline != condition.deadline:
        await execute(session, MoveDeadline(condition_id=condition.id, to=checked.deadline), actor=Actor.SYSTEM)
        await session.refresh(condition)
    return checked.fire


@job(name="conditions.check")
async def check_condition(session: AsyncSession, condition_id: str) -> None:
    """Check a condition once: it fires when its check says so, or once its deadline has come."""
    condition = await _locked(session, UUID(condition_id))
    if condition is None or condition.fired_at is not None:
        return
    now = clock.now()
    by: FiredBy | None = "check" if await _check(session, condition, now) else None
    if by is None and condition.deadline is not None and condition.deadline <= now:
        by = "deadline"
    if by is not None:
        await execute(session, FireCondition(condition_id=condition.id, by=by), actor=Actor.SYSTEM)
