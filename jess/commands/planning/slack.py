"""
How far each item can slip before something is late (features §19b): its latest end, worked out back from due dates.

An item has to end by its own due date, by that of anything it is in, and early enough for each item that comes after
it. One that comes after may slip too, as long as it takes and until its own latest end; but one that is held, at a time
you chose, never moves. With no due date and nothing held further on, nothing says when it has to end.
"""

from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import NamedTuple
from uuid import UUID


@dataclass(frozen=True)
class Slipping:
    """An open item, as far as its slack goes."""

    id: UUID
    parent_id: UUID | None = None
    # When it is planned; None: it has no time yet, and takes its `length` all the same
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    length: timedelta = timedelta(0)
    # The end of its due date
    due_at: datetime | None = None
    # At a time you chose: what comes before it is done by then
    held: bool = False
    after: frozenset[UUID] = frozenset()

    @property
    def takes(self) -> timedelta:
        return self.ends_at - self.starts_at if self.starts_at and self.ends_at else self.length


class LatestEnd(NamedTuple):
    at: datetime
    # Whose due date, or time you chose, says so
    because: UUID
    # By the time it is held at; otherwise by its due date
    held: bool


class _Node(NamedTuple):
    """An item's latest start, or its latest end."""

    item_id: UUID
    start: bool


class _Graph:
    def __init__(self, items: Iterable[Slipping]) -> None:
        self._items = {each.id: each for each in items}
        self._next: dict[UUID, list[UUID]] = defaultdict(list)
        self._under: dict[UUID, list[UUID]] = defaultdict(list)
        for each in self._items.values():
            for blocker in sorted(each.after):
                self._next[blocker].append(each.id)
            if each.parent_id is not None and each.parent_id in self._items:
                self._under[each.parent_id].append(each.id)

    def latest_ends(self) -> dict[UUID, LatestEnd]:
        found: dict[_Node, LatestEnd] = {}
        for node in self._in_order():
            if limits := list(self._limits(node, found)):
                found[node] = min(limits)
        return {node.item_id: latest for node, latest in found.items() if not node.start}

    def _limits(self, node: _Node, found: dict[_Node, LatestEnd]) -> Iterator[LatestEnd]:
        item = self._items[node.item_id]
        if node.start and item.held and item.starts_at:
            yield LatestEnd(item.starts_at, item.id, held=True)
        if not node.start and item.due_at:
            yield LatestEnd(item.due_at, item.id, held=False)
        for each in self._rests_on(node):
            if (latest := found.get(each)) is None:
                continue
            # From its own end to its start: all the time it takes
            yield latest._replace(at=latest.at - item.takes) if node.start and not each.start else latest

    def _rests_on(self, node: _Node) -> list[_Node]:
        item = self._items[node.item_id]
        if not node.start:
            starts = [_Node(each, start=True) for each in self._next[item.id]]
            if item.parent_id is not None and item.parent_id in self._items:
                return [_Node(item.parent_id, start=False), *starts]
            return starts
        if item.held:
            return []
        # Of something with others under it, those are what has to start
        return [_Node(each, start=True) for each in self._under[item.id]] or [_Node(item.id, start=False)]

    def _in_order(self) -> Iterator[_Node]:
        """Each after all it rests on. In a loop, which no plan can keep, one of them is left out."""
        seen: set[_Node] = set()
        for item_id in sorted(self._items):
            left = [(_Node(item_id, start=False), False)]
            while left:
                node, ready = left.pop()
                if ready:
                    yield node
                elif node not in seen:
                    seen.add(node)
                    left.append((node, True))
                    left += [(each, False) for each in self._rests_on(node) if each not in seen]


def latest_ends(items: Iterable[Slipping]) -> dict[UUID, LatestEnd]:
    """The latest each open item can end. Those nothing says it of are left out."""
    return _Graph(items).latest_ends()
