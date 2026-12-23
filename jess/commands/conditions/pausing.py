"""
Pausing a condition or a follow-up (features §9, Stop): it isn't checked until a day, or until resumed.

A follow-up is a condition with a deadline, as a reminder on its item (tech §3.3): pausing it pauses its condition, and
so does pausing its space. A reminder you set on a condition is never paused: reminders you set always come. While
paused, the condition's wake moves on to its next check with no check (`polling`); its deadline is kept, and once the
pause ends, its next check fires it if the deadline has passed.
"""

from datetime import date, datetime, timedelta
from typing import Self
from uuid import UUID

from sqlalchemy import ColumnElement, exists, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.conditions.specs import ItemStatusIs, OnCondition
from jess.commands.conditions.words import waits_for
from jess.commands.items.common import Preset, quoted
from jess.commands.layer import Actor, Command, CommandError, Done, NotFoundError, execute
from jess.commands.pauses import RESUMED, NotPausedError, is_paused, pause_covers, pause_values, until_words
from jess.commands.series import clock
from jess.db.models import Item, Space
from jess.db.reminder_models import Condition, Reminder


class ConditionNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such condition")


class ConditionFiredError(CommandError):
    code = "condition_fired"

    def __init__(self) -> None:
        super().__init__("It came true already, so there is nothing to pause")


class ReminderAlwaysComesError(CommandError):
    code = "reminder_always_comes"

    def __init__(self) -> None:
        super().__init__("Reminders you set always come: remove it instead")


def space_paused(at: datetime) -> ColumnElement[bool]:
    """In SQL: the condition is a follow-up's, in a space paused at that moment."""
    return exists(
        select(Reminder.id)
        .join(Item, Item.id == Reminder.item_id)
        .join(Space, Space.id == Item.space_id)
        .where(
            Reminder.condition_id == Condition.id,
            Item.preset == Preset.FOLLOW_UP.value,
            pause_covers(Space.paused, Space.paused_until, at),
        )
    )


def held(at: datetime) -> ColumnElement[bool]:
    """In SQL: the condition's pause, or its follow-up's space's, holds that moment."""
    return or_(pause_covers(Condition.paused, Condition.paused_until, at), space_paused(at))


async def _pausable(session: AsyncSession, condition_id: UUID) -> tuple[Condition, str, UUID | None]:
    """The condition, locked, with how it is said and its space; refused when it fired, or is a reminder you set."""
    query = select(Condition).where(Condition.id == condition_id).with_for_update()
    condition = (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()
    if condition is None:
        raise ConditionNotFoundError
    if condition.fired_at is not None:
        raise ConditionFiredError
    owner = select(Item.title, Item.preset, Item.space_id).join(Reminder, Reminder.item_id == Item.id)
    row = (await session.execute(owner.where(Reminder.condition_id == condition.id))).one_or_none()
    if row is None:
        return condition, f"The check for when {await waits_for(session, condition)}", None
    title, preset, space_id = row
    if preset != Preset.FOLLOW_UP.value:
        raise ReminderAlwaysComesError
    return condition, quoted(title), space_id


class PauseCondition(Command[None]):
    """Pause a condition or a follow-up until a day, or until resumed: it isn't checked meanwhile."""

    command = "conditions.pause"
    condition_id: UUID
    # None: until resumed
    until: date | None = None

    async def apply(self, session: AsyncSession) -> Done[None]:
        condition, said, space_id = await _pausable(session, self.condition_id)
        values = await pause_values(session, self.until)
        await session.execute(update(Condition).where(Condition.id == condition.id).values(**values))
        words = await until_words(session, values["paused_until"])  # pyright: ignore[reportArgumentType]
        return Done(f"{said} is paused {words}. It isn't checked meanwhile.", None, space_id=space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(condition_id=await example_follow_up(session))


class ResumeCondition(Command[None]):
    command = "conditions.resume"
    condition_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        condition, said, space_id = await _pausable(session, self.condition_id)
        if not is_paused(condition.paused, condition.paused_until):
            raise NotPausedError(said)
        await session.execute(update(Condition).where(Condition.id == condition.id).values(**RESUMED))
        return Done(f"Resumed {said[:1].lower()}{said[1:]}", None, space_id=space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        condition_id = await example_follow_up(session)
        await execute(session, PauseCondition(condition_id=condition_id), actor=Actor.YOU)
        return cls(condition_id=condition_id)


async def example_follow_up(session: AsyncSession) -> UUID:
    """A follow-up, "Chase Marta", when "Get the invoice" is done, or in a week. Return its condition's id."""
    from jess.commands.items.create import example_item  # noqa: PLC0415 - items set conditions

    invoice = await example_item(session, "Get the invoice")
    deadline = clock.now().replace(microsecond=0) + timedelta(days=7)
    wake = OnCondition(condition=ItemStatusIs(item_id=invoice.id), deadline=deadline)
    chase = await example_item(session, "Chase Marta", space_id=invoice.space_id, preset=Preset.FOLLOW_UP, wake=wake)
    query = select(Reminder.condition_id).where(Reminder.item_id == chase.id)
    condition_id = (await session.execute(query)).scalar_one()
    assert condition_id is not None  # noqa: S101 - a follow-up's reminder is on its condition
    return condition_id
