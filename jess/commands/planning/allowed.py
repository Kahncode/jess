"""
Where time off lets a task be (tech §3.11).

Never while its space is off, but for what your rules for it, or a yes, let through; and in the hours the others lend it.
"""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from uuid import UUID

from jess.commands.planning.tasks import Wanted
from jess.commands.scheduling import spans
from jess.commands.scheduling.can_happen import Book
from jess.commands.scheduling.inheritance import Placed
from jess.commands.time_off.off import Asking, OffTimes
from jess.solver.types import Limit, Priority, Span, Strength


@dataclass(frozen=True)
class DuringOff:
    """What time off says of each item."""

    off: OffTimes
    wanted: Mapping[UUID, Wanted]

    def _minutes(self, item_id: UUID) -> int | None:
        """All of it, never a part: half of a long task is no small one."""
        return self.wanted[item_id].length if item_id in self.wanted else None

    def closed(self, item: Placed) -> tuple[spans.Span, ...]:
        return self.off.closed(item, self._minutes(item.id))

    def asking(self, item: Placed) -> tuple[Asking, ...]:
        wanted = self.wanted.get(item.id)
        if wanted is None:
            return ()
        return self.off.asking(item, wanted.length, wanted.title, urgent=wanted.priority is Priority.URGENT)

    def limits(self, items: Sequence[Placed]) -> list[Limit]:
        """The most of each allowed window on each day. Nothing gives way for it, and no exception breaks it."""
        found = []
        for time_off_id, fine in self.off.fine.items():
            space_id = next(each.space_id for each in self.off.found if each.id == time_off_id)
            mine = [each for each in items if each.space_id == space_id]
            for index, opening in enumerate(fine.openings):
                tasks = frozenset(each.id for each in mine if opening.lets(each.mode, self._minutes(each.id)))
                if (most := opening.window.minutes_a_day) is None or not tasks:
                    continue
                within = (Span(starts_at=opening.whole.starts_at, ends_at=opening.whole.ends_at),)
                made = uuid.uuid5(time_off_id, str(index))
                found.append(Limit(id=made, strength=Strength.ALWAYS, tasks=tasks, spans=within, minutes=most))
        return found


def lent_to(book: Book, off: OffTimes, space_id: UUID) -> tuple[spans.Span, ...]:
    """Beside its own hours: those the other spaces have for work while they are off, and what its own rules open."""
    found: list[spans.Span] = [*off.opened(space_id)]
    for other, times in off.by_space.items():
        if other != space_id:
            found += spans.meeting(book.asked.windows(book.work_windows_of(other)), times)
    return spans.merged(found)


def where_allowed(book: Book, item: Placed, during: DuringOff) -> tuple[spans.Span, ...]:
    """
    Where a window of yours meets the hours of all it depends on, never while its space is off.

    What your rules for the time off let through needs no window: they say the hours themselves.

    The rules are the solver's to weigh.
    """
    off, closed = during.off.of(item.space_id), during.closed(item)
    let_in = spans.without(off, closed)
    return _reached(book, item, spans.merged([*spans.without(book.asked.windows(book.every_window), off), *let_in]))


def may_ask(book: Book, item: Placed, during: DuringOff) -> tuple[Asking, ...]:
    """Where it could be all the same, in a window of yours, if you said yes to it."""
    yours = book.asked.windows(book.every_window)
    found = during.asking(item)
    return tuple(replace(each, spans=_reached(book, item, spans.meeting(each.spans, yours))) for each in found)


def _reached(book: Book, item: Placed, found: tuple[spans.Span, ...]) -> tuple[spans.Span, ...]:
    for each in book.asked.theirs(item):
        found = spans.meeting(found, each.spans)
    return found
