"""
Your scheduling rules (features §7, D85): one row each, whichever page it was set on, so there is one list of them.

Some kinds are there once for what they apply to (`SINGLE_KINDS`): a second would contradict the first, so it is refused.
"""

import uuid
from collections import defaultdict
from datetime import time, timedelta
from typing import Any, Self
from uuid import UUID

from psycopg.errors import UniqueViolation
from pydantic import BaseModel, ConfigDict
from sqlalchemy import delete, insert, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.items.common import Mode, Preset
from jess.commands.items.create import example_item
from jess.commands.layer import Actor, Command, CommandError, Done, NotFoundError, execute
from jess.commands.scheduling.kinds import (
    COLUMNS,
    AnyParameters,
    HoursRule,
    Kind,
    LimitDayRule,
    LongestTaskRule,
    NoGoRule,
    OwnWordsRule,
    Parameters,
    Strength,
    from_columns,
    to_columns,
    words,
)
from jess.commands.scheduling.scope import Scope, ScopeView, named, space_of
from jess.commands.scheduling.windows import WindowNotFoundError
from jess.commands.series import clock
from jess.db.models import Item, Space
from jess.db.scheduling_models import RuleWindow, SchedulingRule, Window
from jess.db.user import require_user

_WEEK_AND_A_DAY = timedelta(days=8)


class NewRule(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    parameters: Parameters
    strength: Strength = Strength.WHEN_POSSIBLE
    applies_to: Scope = Scope()


class RuleView(BaseModel):
    id: UUID
    parameters: AnyParameters
    strength: Strength
    applies_to: ScopeView
    # Only one in your own words may be off: it stays in the list, and nothing follows it
    is_on: bool = True


class RuleNotFoundError(NotFoundError):
    def __init__(self) -> None:
        super().__init__("No such rule")


class RuleExistsError(CommandError):
    code = "rule_exists"

    def __init__(self, kind: Kind) -> None:
        super().__init__("There is a rule of this kind for it already: change that one")
        self.kind = kind

    def details(self) -> dict[str, Any]:
        return {"kind": self.kind}


class OtherKindError(CommandError):
    code = "other_kind"

    def __init__(self) -> None:
        super().__init__("A rule keeps its kind: remove it, and add the other")


class AlwaysOnError(CommandError):
    code = "always_on"

    def __init__(self) -> None:
        super().__init__("Only a rule in the user's own words is turned off: remove this one instead")


async def list_rules(session: AsyncSession, rule_id: UUID | None = None) -> list[RuleView]:
    """
    Every rule, whichever page it was set on, the oldest first; or the one asked for.

    One for a week that is over holds no more, so it isn't among them. A day is left for your time zone.
    """
    query = (
        select(SchedulingRule, Space.name, Item.title)
        .outerjoin(Space, Space.id == SchedulingRule.space_id)
        .outerjoin(Item, Item.id == SchedulingRule.item_id)
        .order_by(SchedulingRule.id)
        .execution_options(populate_existing=True)
    )
    if rule_id is not None:
        query = query.where(SchedulingRule.id == rule_id)
    else:
        holds = SchedulingRule.week >= clock.now().date() - _WEEK_AND_A_DAY
        query = query.where(or_(SchedulingRule.week.is_(None), holds))
    windows: dict[UUID, list[UUID]] = defaultdict(list)
    for owner, window_id in await session.execute(select(RuleWindow.rule_id, RuleWindow.window_id)):
        windows[owner].append(window_id)
    return [
        RuleView(
            id=row.id,
            parameters=from_columns(row.kind, {name: getattr(row, name) for name in COLUMNS}, windows[row.id]),
            strength=Strength(row.strength),
            applies_to=ScopeView(
                space_id=row.space_id,
                item_id=row.item_id,
                mode=Mode(row.mode) if row.mode else None,
                name=space if row.space_id else title,
            ),
            is_on=row.is_on,
        )
        for row, space, title in (await session.execute(query))
    ]


async def get_rule(session: AsyncSession, rule_id: UUID) -> RuleView:
    """The rule, locked until the transaction ends."""
    await session.execute(select(SchedulingRule.id).where(SchedulingRule.id == rule_id).with_for_update())
    if not (found := await list_rules(session, rule_id)):
        raise RuleNotFoundError
    return found[0]


async def _save_windows(session: AsyncSession, rule_id: UUID, wanted: tuple[UUID, ...]) -> None:
    query = select(Window.id).where(Window.id.in_(wanted)).with_for_update(read=True, key_share=True)
    if len((await session.execute(query)).scalars().all()) != len(wanted):
        raise WindowNotFoundError
    old = set((await session.execute(select(RuleWindow.window_id).where(RuleWindow.rule_id == rule_id))).scalars())
    if gone := old - set(wanted):
        await session.execute(delete(RuleWindow).where(RuleWindow.rule_id == rule_id, RuleWindow.window_id.in_(gone)))
    user_id = await require_user(session)
    if added := [each for each in wanted if each not in old]:
        rows = [{"id": uuid.uuid7(), "user_id": user_id, "rule_id": rule_id, "window_id": each} for each in added]
        await session.execute(insert(RuleWindow), rows)


async def insert_rule(session: AsyncSession, new: NewRule) -> UUID:
    return await insert_parameters(session, new.parameters, new.strength, new.applies_to)


async def insert_parameters(
    session: AsyncSession, parameters: Parameters | OwnWordsRule, strength: Strength, applies_to: Scope
) -> UUID:
    rule_id = uuid.uuid7()
    values = {"kind": parameters.kind, "strength": strength, **to_columns(parameters), **applies_to.model_dump()}
    try:
        await session.execute(insert(SchedulingRule).values(id=rule_id, user_id=await require_user(session), **values))
    except IntegrityError as error:
        if isinstance(error.orig, UniqueViolation):
            raise RuleExistsError(parameters.kind) from error
        raise
    if isinstance(parameters, HoursRule):
        await _save_windows(session, rule_id, parameters.windows)
    return rule_id


async def update_rule(
    session: AsyncSession, rule_id: UUID, parameters: Parameters | OwnWordsRule, strength: Strength
) -> None:
    """Changed parameters raise its revision, so an older change of them can't be undone over this one."""
    values: dict[str, Any] = {"strength": strength, **to_columns(parameters)}
    if (await get_rule(session, rule_id)).parameters != parameters:
        values["revision"] = SchedulingRule.revision + 1
    await session.execute(update(SchedulingRule).where(SchedulingRule.id == rule_id).values(**values))
    if isinstance(parameters, HoursRule):
        await _save_windows(session, rule_id, parameters.windows)


async def delete_rule(session: AsyncSession, rule_id: UUID) -> None:
    await session.execute(delete(RuleWindow).where(RuleWindow.rule_id == rule_id))
    await session.execute(delete(SchedulingRule).where(SchedulingRule.id == rule_id))


class AddRule(Command[RuleView], NewRule):
    command = "rules.add"

    async def apply(self, session: AsyncSession) -> Done[RuleView]:
        scope, space_id = await named(session, self.applies_to)
        view = await get_rule(session, await insert_rule(session, self))
        return Done(f"Added a rule{scope.words()}: {words(self.parameters)}", view, space_id=space_id)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:  # noqa: ARG003
        blackout = NoGoRule(starts=time(12), ends=time(14), days=(0, 1, 2, 3, 4))
        return cls(parameters=blackout, strength=Strength.ASK_FIRST, applies_to=Scope(mode=Mode.CALL))


class ChangeRule(Command[RuleView]):
    """
    Change its parameters, all of them given, how strict it is, or both. It keeps its kind and what it applies to.

    One in your own words is also turned off and on here, and says something else only by another yes to its card.
    """

    command = "rules.change"
    rule_id: UUID
    parameters: Parameters | None = None
    strength: Strength | None = None
    is_on: bool | None = None

    async def apply(self, session: AsyncSession) -> Done[RuleView]:
        rule = await get_rule(session, self.rule_id)
        if self.is_on is not None:
            if rule.parameters.kind is not Kind.OWN_WORDS:
                raise AlwaysOnError
            turned = update(SchedulingRule).where(SchedulingRule.id == rule.id).values(is_on=self.is_on)
            await session.execute(turned)
        parameters = self.parameters or rule.parameters
        if parameters.kind != rule.parameters.kind:
            raise OtherKindError
        await update_rule(session, rule.id, parameters, self.strength or rule.strength)
        view = await get_rule(session, rule.id)
        scope = view.applies_to
        verb = "Changed" if self.is_on in (None, rule.is_on) else "Turned on" if self.is_on else "Turned off"
        summary = f"{verb} a rule{scope.words()}: {words(parameters)}"
        return Done(summary, view, space_id=await space_of(session, scope))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        project = await example_item(session, "Garden", preset=Preset.PROJECT)
        new = AddRule(parameters=LimitDayRule(minutes=120), applies_to=Scope(item_id=project.id))
        rule = (await execute(session, new, actor=Actor.YOU)).value
        evening = LimitDayRule(tasks=1, starts=time(18), ends=time(0))
        return cls(rule_id=rule.id, parameters=evening, strength=Strength.ALWAYS)


class RemoveRule(Command[None]):
    command = "rules.remove"
    rule_id: UUID

    async def apply(self, session: AsyncSession) -> Done[None]:
        rule = await get_rule(session, self.rule_id)
        await delete_rule(session, rule.id)
        scope = rule.applies_to
        summary = f"Removed a rule{scope.words()}: {words(rule.parameters)}"
        return Done(summary, None, space_id=await space_of(session, scope))

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:
        project = await example_item(session, "Attic", preset=Preset.PROJECT)
        new = AddRule(parameters=LongestTaskRule(minutes=60), applies_to=Scope(item_id=project.id))
        return cls(rule_id=(await execute(session, new, actor=Actor.YOU)).value.id)
