"""
Which windows and days an item gets (tech §3.6): the nearest level that says something wins.

From the nearest: the item itself, its mode, what is above it from its parent up, its space, then everything. Windows
and days are looked for apart: a task that says other windows than its project's still has the project's days. The
windows of an item nothing speaks for are all of yours.
"""

from collections.abc import Collection
from dataclasses import dataclass, field
from uuid import UUID

from sqlalchemy import literal, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.items.common import ItemNotFoundError, Mode
from jess.commands.scheduling.kinds import HoursRule
from jess.commands.scheduling.parts import NamedPerson
from jess.commands.scheduling.rules import RuleView, list_rules
from jess.db.models import Item, ItemPerson, Person


@dataclass(frozen=True)
class Placed:
    """An item, and what it is under."""

    id: UUID
    space_id: UUID
    mode: Mode | None
    place_id: UUID | None
    # From its parent up
    above: tuple[UUID, ...]
    # Those it needs to reach, all of them together (D140)
    people: tuple[NamedPerson, ...] = ()


@dataclass(frozen=True)
class HoursRules:
    """Every rule of the kind `hours`, by what it is on: one at most for each."""

    everything: RuleView | None = None
    spaces: dict[UUID, RuleView] = field(default_factory=dict)
    items: dict[UUID, RuleView] = field(default_factory=dict)
    modes: dict[Mode, RuleView] = field(default_factory=dict)

    def levels(self, item: Placed, *, above: bool = False) -> list[RuleView]:
        """Those that speak for the item, the nearest first; without its own with `above`."""
        found = [
            None if above else self.items.get(item.id),
            self.modes.get(item.mode) if item.mode else None,
            *(self.items.get(above) for above in item.above),
            self.spaces.get(item.space_id),
            self.everything,
        ]
        return [rule for rule in found if rule is not None]

    def windows_of(self, item: Placed, *, above: bool = False) -> tuple[RuleView, tuple[UUID, ...]] | None:
        for rule in self.levels(item, above=above):
            if isinstance(rule.parameters, HoursRule) and rule.parameters.windows:
                return rule, rule.parameters.windows
        return None

    def days_of(self, item: Placed, *, above: bool = False) -> tuple[RuleView, tuple[int, ...]] | None:
        for rule in self.levels(item, above=above):
            if isinstance(rule.parameters, HoursRule) and rule.parameters.days is not None:
                return rule, rule.parameters.days
        return None


async def read_hours_rules(session: AsyncSession) -> HoursRules:
    everything, spaces, items, modes = None, {}, {}, {}
    for rule in await list_rules(session):
        on = rule.applies_to
        if not isinstance(rule.parameters, HoursRule):
            continue
        if on.space_id is not None:
            spaces[on.space_id] = rule
        elif on.item_id is not None:
            items[on.item_id] = rule
        elif on.mode is not None:
            modes[on.mode] = rule
        else:
            everything = rule
    return HoursRules(everything, spaces, items, modes)


async def read_placed(session: AsyncSession, item_ids: Collection[UUID]) -> list[Placed]:
    """The items, each with those above it. Refused when one doesn't exist."""
    start = select(Item.id.label("item_id"), Item.parent_id, literal(1).label("depth")).where(Item.id.in_(item_ids))
    above = start.cte("above", recursive=True)
    parent = aliased(Item)
    step = select(above.c.item_id, parent.parent_id, above.c.depth + 1).join(parent, parent.id == above.c.parent_id)
    above = above.union_all(step)
    query = select(above.c.item_id, above.c.parent_id).where(above.c.parent_id.is_not(None)).order_by(above.c.depth)
    parents: dict[UUID, list[UUID]] = {}
    for item_id, parent_id in await session.execute(query):
        parents.setdefault(item_id, []).append(parent_id)
    reached: dict[UUID, list[NamedPerson]] = {}
    with_them = (
        select(ItemPerson.item_id, Person.id, Person.name)
        .join(Item, Item.id == ItemPerson.item_id)
        .join(Person, Person.id == ItemPerson.person_id)
        .where(Item.id.in_(item_ids), Item.reach_people)
        .order_by(ItemPerson.id)
    )
    for item_id, person_id, name in await session.execute(with_them):
        reached.setdefault(item_id, []).append(NamedPerson(id=person_id, name=name))
    rows = select(Item.id, Item.space_id, Item.mode, Item.place_id).where(Item.id.in_(item_ids))
    found = [
        Placed(
            item_id,
            space_id,
            Mode(mode) if mode else None,
            place_id,
            tuple(parents.get(item_id, ())),
            tuple(reached.get(item_id, ())),
        )
        for item_id, space_id, mode, place_id in (await session.execute(rows))
    ]
    if len(found) != len(set(item_ids)):
        raise ItemNotFoundError
    return found
