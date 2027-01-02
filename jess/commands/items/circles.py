"""
No item waits for itself, through what blocks it or through what it is in (features §3).

An item starts once what blocks it has ended, and once what it is in may start. It ends once all that is in it has. What
is blocked by something in it waits for that only to end, so the rest of it is free to start, as the planner has it.
"""

from collections import defaultdict
from collections.abc import Collection, Iterable, Iterator
from itertools import pairwise
from typing import Any, NamedTuple
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from jess.commands.items.common import OPEN_STATUSES, ItemRef, QuotesItemError, quoted
from jess.db.models import Item, ItemLink


class ChainItem(ItemRef):
    """`is_in_next`: it is in the next one of the chain, and waits with it, rather than for it."""

    is_in_next: bool = False


class BlocksLoopError(QuotesItemError):
    """`chain`: each waits for the next one, or is in it, and the last would wait for the first."""

    code = "blocks_loop"

    def __init__(self, chain: list[ChainItem]) -> None:
        words = quoted(chain[0].title) + (" is in " if chain[0].is_in_next else " already waits for ")
        for each in chain[1:-1]:
            words += quoted(each.title) + (", which is in " if each.is_in_next else ", which waits for ")
        super().__init__(chain[0], f"{words}{quoted(chain[-1].title)}: they can't wait for each other", *chain[1:])
        self.chain = chain

    def details(self) -> dict[str, Any]:
        return {"chain": [each.model_dump(mode="json") for each in self.chain]}


class BlocksWhatIsInItError(QuotesItemError):
    """It is done only once what is in it is, so that can't wait for it."""

    code = "blocks_what_is_in_it"

    def __init__(self, item: ItemRef, inside: ItemRef) -> None:
        super().__init__(item, f"{quoted(inside.title)} can't be in {quoted(item.title)} and wait for it", inside)


class _Point(NamedTuple):
    """An item's end, or its start."""

    item_id: UUID
    is_end: bool


class _Waits:
    """What the start and the end of each item come after."""

    def __init__(self, links: Iterable[tuple[UUID, UUID]], parents: dict[UUID, UUID | None]) -> None:
        self._parents = parents
        self.links = list(links)
        self._under: dict[UUID, list[UUID]] = defaultdict(list)
        for each, parent in parents.items():
            if parent is not None:
                self._under[parent].append(each)
        self._blockers: dict[UUID, list[UUID]] = defaultdict(list)
        for blocker, blocked in self.links:
            if not self.is_in(blocker, blocked):
                self._blockers[blocked].append(blocker)

    def is_in(self, item_id: UUID, other_id: UUID) -> bool:
        """Whether it is the other, or in it, however deep."""
        at: UUID | None = item_id
        while at is not None and at != other_id:
            at = self._parents.get(at)
        return at is not None

    def _after(self, point: _Point) -> Iterator[_Point]:
        each = point.item_id
        if point.is_end:
            yield _Point(each, is_end=False)
            yield from (_Point(child, is_end=True) for child in self._under[each])
            return
        yield from (_Point(blocker, is_end=True) for blocker in self._blockers[each])
        if (parent := self._parents.get(each)) is not None:
            yield _Point(parent, is_end=False)

    def way(self, start: _Point, goal: _Point) -> list[_Point]:
        """The shortest from one to what it comes after, or back to itself. Empty: there is none."""
        # What each was found from, a step further at each turn
        found: dict[_Point, _Point] = {}
        last = [start]
        while last and goal not in found:
            points, last = last, []
            for point in points:
                for each in self._after(point):
                    if each not in found:
                        found[each] = point
                        last.append(each)
        if goal not in found:
            return []
        way = [goal, found[goal]]
        while way[-1] != start:
            way.append(found[way[-1]])
        return way[::-1]


async def _read(session: AsyncSession, *item_ids: UUID, only_open: bool) -> tuple[_Waits, dict[UUID, str]]:
    """Every `blocks` link, what these items and those linked are in, and the names of them all."""
    query = select(ItemLink.from_item_id, ItemLink.to_item_id).where(ItemLink.kind == "blocks").order_by(ItemLink.id)
    links = [(blocker, blocked) for blocker, blocked in await session.execute(query)]
    ends = select(ItemLink.id).where(
        ItemLink.kind == "blocks", or_(ItemLink.from_item_id == Item.id, ItemLink.to_item_id == Item.id)
    )
    line = select(Item.id, Item.parent_id).where(or_(Item.id.in_(item_ids), ends.exists())).cte("line", recursive=True)
    parent = aliased(Item)
    line = line.union(select(parent.id, parent.parent_id).where(parent.id == line.c.parent_id))
    read = select(Item.id, Item.parent_id, Item.title, Item.status).where(Item.id.in_(select(line.c.id)))
    rows = (await session.execute(read.order_by(Item.id))).all()
    if only_open:
        closed = {row.id for row in rows if row.status not in OPEN_STATUSES}
        links = [link for link in links if closed.isdisjoint(link)]
    return _Waits(links, {row.id: row.parent_id for row in rows}), {row.id: row.title for row in rows}


def _refusal(way: list[_Point], titles: dict[UUID, str]) -> BlocksLoopError:
    """An agent's key names only those it can see."""
    steps = [
        (at.item_id, not at.is_end and not after.is_end) for at, after in pairwise(way) if at.item_id != after.item_id
    ]
    if way[-1].item_id != way[0].item_id:
        steps.append((way[-1].item_id, False))
    shown = [
        ChainItem(id=each, title=titles[each], is_in_next=is_in and index + 1 < len(steps))
        for index, (each, is_in) in enumerate(steps)
        if each in titles
    ]
    return BlocksLoopError(shown)


async def check_blocks(session: AsyncSession, source_id: UUID, target_id: UUID) -> None:
    """
    Before the target waits for the source: refused when the target would wait for itself.

    Links of what is done or dropped count too, as it may be opened again. The caller holds the tree's lock.
    """
    waits, titles = await _read(session, source_id, target_id, only_open=False)
    source, target = (ItemRef(id=each, title=titles[each]) for each in (source_id, target_id))
    if waits.is_in(target_id, source_id):
        raise BlocksWhatIsInItError(source, target)
    if waits.is_in(source_id, target_id):
        # It only says what is so: the target ends after all that is in it
        return
    if way := waits.way(_Point(source_id, is_end=True), _Point(target_id, is_end=False)):
        raise _refusal(way, titles)


async def check_moved(session: AsyncSession, item_ids: Collection[UUID]) -> None:
    """
    Once these items are in another parent, or in none: refused when one, or something in it, now waits for itself.

    Only what is still open counts: a blocker that is done holds no move. The caller holds the tree's lock.
    """
    waits, titles = await _read(session, *item_ids, only_open=True)
    moved = [each for each in titles if any(waits.is_in(each, item_id) for item_id in item_ids)]
    for blocker, blocked in waits.links:
        if blocked in moved and waits.is_in(blocked, blocker):
            raise BlocksWhatIsInItError(*(ItemRef(id=each, title=titles[each]) for each in (blocker, blocked)))
    for each in moved:
        end = _Point(each, is_end=True)
        if way := waits.way(end, end):
            raise _refusal(way, titles)
