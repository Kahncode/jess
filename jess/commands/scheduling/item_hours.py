"""
When an item can happen, set from its page in one go: its windows, its days and its weekly maximum (features §7).

They are written as rules on the item, `hours` and `limit_week`, so they are in the list of your rules like any other.
"""

from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import Preset
from jess.commands.items.create import example_item
from jess.commands.layer import Actor, Command, Done, execute
from jess.commands.scheduling.kinds import (
    Days,
    HoursRule,
    Kind,
    LimitWeekRule,
    Parameters,
    Strength,
    WeekMinutes,
    WindowIds,
)
from jess.commands.scheduling.rules import NewRule, RuleView, delete_rule, insert_rule, list_rules, update_rule
from jess.commands.scheduling.scope import Scope, named
from jess.commands.scheduling.windows import AddWindow
from jess.db.scheduling_models import SchedulingRule


class ItemHours(BaseModel):
    """What the item says itself. What it leaves out is inherited: with nothing said, it follows what is above it."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    windows: WindowIds = ()
    days: Days | None = None
    # At most so long a week, with everything under it
    week_minutes: WeekMinutes | None = None
    strength: Strength = Strength.WHEN_POSSIBLE


class SetItemHours(Command[list[RuleView]]):
    """In place of what the item said before. It answers the item's rules of these two kinds."""

    command = "items.set_hours"
    item_id: UUID
    hours: ItemHours

    async def apply(self, session: AsyncSession) -> Done[list[RuleView]]:
        # Locks the item, so two writes at once never both add a rule
        on = Scope(item_id=self.item_id)
        scope, space_id = await named(session, on)
        given = self.hours
        wanted: dict[Kind, Parameters | None] = {
            Kind.HOURS: HoursRule(windows=given.windows, days=given.days) if given.windows or given.days else None,
            Kind.LIMIT_WEEK: LimitWeekRule(minutes=given.week_minutes) if given.week_minutes else None,
        }
        query = select(SchedulingRule.kind, SchedulingRule.id).where(on.matches(), SchedulingRule.kind.in_(wanted))
        there = dict((await session.execute(query)).all())
        for kind, parameters in wanted.items():
            rule_id = there.get(kind)
            if parameters is None:
                if rule_id is not None:
                    await delete_rule(session, rule_id)
            elif rule_id is None:
                await insert_rule(session, NewRule(parameters=parameters, strength=given.strength, applies_to=on))
            else:
                await update_rule(session, rule_id, parameters, given.strength)
        rules = [
            rule
            for rule in await list_rules(session)
            if rule.applies_to.item_id == self.item_id and rule.parameters.kind in wanted
        ]
        return Done(f'Changed when "{scope.name}" can happen', rules, space_id=space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        project = await example_item(session, "Contoso", preset=Preset.PROJECT)
        week = {"weekly": [{"day": 1, "starts": "10:00", "ends": "17:00"}]}
        windows = [
            (await execute(session, AddWindow.model_validate({"name": name, "hours": week}), actor=Actor.YOU)).value.id
            for name in ("Studio", "Studio, late")
        ]
        before = cls(item_id=project.id, hours=ItemHours(windows=(windows[0],)))
        await execute(session, before, actor=Actor.YOU)
        hours = ItemHours(windows=(windows[1],), days=(1, 2, 3), week_minutes=16 * 60, strength=Strength.ASK_FIRST)
        return cls(item_id=project.id, hours=hours)
