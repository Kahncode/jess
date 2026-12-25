"""
When an item can happen, set from its page in one go (features §7).

Its windows, days and weekly maximum are written as rules on the item, `hours` and `limit_week`, so they are in the list of your rules like
any other. The opening hours are those of its place when it has one, so of every item there, and else its own.
"""

from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import Preset, get_item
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
from jess.commands.scheduling.opening import NewOpening, Reached
from jess.commands.scheduling.rules import NewRule, RuleView, delete_rule, insert_rule, list_rules, update_rule
from jess.commands.scheduling.scope import Scope, named
from jess.commands.scheduling.windows import AddWindow
from jess.db.models import Item
from jess.db.scheduling_models import SchedulingRule


class TheirOpening(BaseModel):
    """The opening hours to set. None: they can be reached at any time."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    opening: NewOpening | None = None


class ItemHours(BaseModel):
    """What the item says itself. What it leaves out is inherited: with nothing said, it follows what is above it."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    windows: WindowIds = ()
    days: Days | None = None
    # At most so long a week, with everything under it
    week_minutes: WeekMinutes | None = None
    # Of its hours and its weekly maximum. None: each rule there is keeps its own, and a new one is when possible
    strength: Strength | None = None
    # Of its place, or its own without one. None: as they are
    theirs: TheirOpening | None = None


async def _save_theirs(session: AsyncSession, item: Item, opening: NewOpening | None) -> None:
    own = Reached(item_id=item.id)
    place = Reached(place_id=item.place_id) if item.place_id else None
    if opening is not None:
        await (place or own).save_opening(session, opening)
    elif place:
        await place.delete_opening(session)
    if place or opening is None:
        await own.delete_opening(session)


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
        query = select(SchedulingRule.kind, SchedulingRule.id, SchedulingRule.strength).where(
            on.matches(), SchedulingRule.kind.in_(wanted)
        )
        there = {kind: (rule_id, Strength(own)) for kind, rule_id, own in await session.execute(query)}
        for kind, parameters in wanted.items():
            rule_id, own = there.get(kind, (None, Strength.WHEN_POSSIBLE))
            strength = given.strength or own
            if parameters is None:
                if rule_id is not None:
                    await delete_rule(session, rule_id)
            elif rule_id is None:
                await insert_rule(session, NewRule(parameters=parameters, strength=strength, applies_to=on))
            else:
                await update_rule(session, rule_id, parameters, strength)
        if given.theirs is not None:
            await _save_theirs(session, await get_item(session, self.item_id), given.theirs.opening)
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
        opening = NewOpening.model_validate({"time_zone": "Europe/London", "hours": week})
        hours = ItemHours(
            windows=(windows[1],),
            days=(1, 2, 3),
            week_minutes=16 * 60,
            strength=Strength.ASK_FIRST,
            theirs=TheirOpening(opening=opening),
        )
        return cls(item_id=project.id, hours=hours)
