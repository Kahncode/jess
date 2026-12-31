"""Setting a watch, on an item of yours or a follow-up of its own, and what its card and its looks change (tech §3.3)."""

import uuid
from datetime import timedelta
from typing import Annotated, Any, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.conditions.pausing import ConditionNotFoundError, PauseCondition
from jess.commands.conditions.setting import refuse_past
from jess.commands.conditions.watch_state import (
    WATCH,
    WatchState,
    broken_matter,
    looks,
    read_watch_state,
)
from jess.commands.decisions.effects import close
from jess.commands.decisions.views import DecisionState
from jess.commands.items.common import Preset
from jess.commands.items.create import CreateItem, example_item
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.reminders.commands import RemoveReminder
from jess.commands.reminders.rows import remindable
from jess.commands.reminders.views import ReminderView
from jess.commands.series import clock
from jess.db.models import Decision, Item
from jess.db.reminder_models import Condition, ConditionState, Reminder
from jess.db.time_models import Wake
from jess.db.user import require_user

HOURLY, SOONEST, RAREST = 60, 15, 7 * 24 * 60
# In a row, before it is said, or its script mended
FAILS = 3

Says = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class WatchSet(BaseModel):
    condition_id: UUID
    item_id: UUID
    title: str
    space_id: UUID


class AddWatch(Command[WatchSet]):
    """Watch a page, or a tool that reads, and tell you once it happened, or at its deadline when it has one."""

    model_config = ConfigDict(frozen=True)
    command = "conditions.watch"
    # After "when": "the ski pass goes on sale"
    says: Says
    script: str
    page: Annotated[str, Field(max_length=2_000)] | None = None
    tool_id: UUID | None = None
    arguments: dict[str, Any] | None = None
    every_min: Annotated[int, Field(ge=SOONEST, le=RAREST)] = HOURLY
    deadline: AwareDatetime | None = None
    # What was seen when it was set
    state: WatchState
    # What it is a reminder on; None: a follow-up of its own, in this space
    item_id: UUID | None = None
    space_id: UUID | None = None
    tainted: bool = False

    @model_validator(mode="after")
    def _one_of_each(self) -> Self:
        if (self.page is None) == (self.tool_id is None) or (self.item_id is None) == (self.space_id is None):
            msg = "It watches a page or a tool, on an item or in a space"
            raise ValueError(msg)
        return self

    async def apply(self, session: AsyncSession) -> Done[WatchSet]:
        if self.deadline is not None:
            await refuse_past(session, self.deadline)
        item = await self._item(session)
        user_id, condition_id, now = await require_user(session), uuid.uuid7(), clock.now()
        names = ("says", "script", "page", "tool_id", "every_min", "deadline")
        values = {name: getattr(self, name) for name in names}
        values["arguments"] = None if self.tool_id is None else self.arguments or {}
        await session.execute(insert(Condition).values(id=condition_id, user_id=user_id, kind=WATCH, **values))
        state = {"condition_id": condition_id, "user_id": user_id, "state": self.state.model_dump_json()}
        await session.execute(insert(ConditionState).values(**state, checked_at=now))
        await session.execute(
            insert(Reminder).values(
                id=uuid.uuid7(), user_id=user_id, item_id=item.id, kind="condition", condition_id=condition_id
            )
        )
        # It has just been looked at
        next_at = now + timedelta(minutes=self.every_min)
        await session.execute(update(Wake).where(Wake.condition_id == condition_id).values(due_at=next_at))
        condition = await session.get_one(Condition, condition_id)
        said = f"I'll tell you when {self.says}. {looks(condition, None)}"
        done = WatchSet(condition_id=condition_id, item_id=item.id, title=item.title, space_id=item.space_id)
        return Done(said, done, space_id=item.space_id)

    async def _item(self, session: AsyncSession) -> Item:
        if self.item_id is not None:
            return await remindable(session, self.item_id)
        title = f"{self.says[0].upper()}{self.says[1:]}"
        made = await CreateItem(title=title, space_id=self.space_id, tainted=self.tainted).apply(session)
        # A follow-up wakes on a condition, which is written next
        await session.execute(update(Item).where(Item.id == made.value.id).values(preset=Preset.FOLLOW_UP))
        return await session.get_one(Item, made.value.id, populate_existing=True)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        beside = await example_item(session, "Buy the skis")
        return cls(
            says="the ski pass goes on sale",
            script="watch_the_ski_pass",
            page="https://slopes.example/pass",
            state=WatchState(sees="Ski pass: not on sale yet"),
            space_id=beside.space_id,
        )


async def _watched(session: AsyncSession, condition_id: UUID) -> tuple[Condition, WatchState, UUID | None]:
    """Locked, with the space of its item."""
    query = select(Condition).where(Condition.id == condition_id, Condition.kind == WATCH).with_for_update()
    condition = (await session.execute(query.execution_options(populate_existing=True))).scalar_one_or_none()
    if condition is None or (state := await read_watch_state(session, condition)) is None:
        raise ConditionNotFoundError
    space = select(Item.space_id).join(Reminder, Reminder.item_id == Item.id)
    space = space.where(Reminder.condition_id == condition_id)
    return condition, state, (await session.execute(space)).scalar_one_or_none()


async def save_state(session: AsyncSession, condition_id: UUID, state: WatchState) -> None:
    values = {"state": state.model_dump_json(), "checked_at": clock.now()}
    await session.execute(update(ConditionState).where(ConditionState.condition_id == condition_id).values(**values))


class LookAgain(Command[None]):
    """Try again, on its card: it looks now, paused or not, and is mended or said again if it still can't tell."""

    command = "conditions.look_again"
    condition_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        condition, state, space_id = await _watched(session, self.condition_id)
        again = {"failures": min(state.failures, FAILS - 1), "mended": False, "told": False}
        await save_state(session, condition.id, state.model_copy(update=again))
        goes_on = update(Condition).where(Condition.id == condition.id).values(paused=False, paused_until=None)
        await session.execute(goes_on)
        await session.execute(update(Wake).where(Wake.condition_id == condition.id).values(due_at=clock.now()))
        return Done(f"I'm looking again whether {condition.says}", None, space_id=space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        made = await execute(session, await AddWatch.example(session), actor=Actor.YOU)
        await execute(session, PauseCondition(condition_id=made.value.condition_id), actor=Actor.YOU)
        return cls(condition_id=made.value.condition_id)


class StopLooking(Command[ReminderView]):
    """Stop, on its card: its reminder goes, and the item stays."""

    command = "conditions.stop_looking"
    condition_id: UUID

    async def apply(self, session: AsyncSession) -> Done[ReminderView]:
        query = select(Reminder.id).where(Reminder.condition_id == self.condition_id)
        if (reminder_id := (await session.execute(query)).scalar_one_or_none()) is None:
            raise ConditionNotFoundError
        return await RemoveReminder(reminder_id=reminder_id).apply(session)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        return cls(condition_id=(await LookAgain.example(session)).condition_id)


class TellsAgain(Command[None]):
    """It works again: its card goes."""

    command = "conditions.tells_again"
    condition_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        condition, _, space_id = await _watched(session, self.condition_id)
        cards = select(Decision).where(
            Decision.matter_key == broken_matter(condition.id), Decision.state == DecisionState.OPEN
        )
        for card in (await session.execute(cards.with_for_update())).scalars().all():
            await close(session, card, DecisionState.DISMISSED, None)
        return Done(f"I can tell again whether {condition.says}", None, space_id=space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        from jess.commands.watching.cards import broken  # noqa: PLC0415 - its answers are these commands

        condition, state, _ = await _watched(session, (await LookAgain.example(session)).condition_id)
        await execute(session, await broken(session, condition, state, "The page didn't answer"), actor=Actor.JESS)
        return cls(condition_id=condition.id)
