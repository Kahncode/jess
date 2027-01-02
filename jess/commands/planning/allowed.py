"""Where time off lets a task be (tech §3.11): never while its space is off, and in the hours the others lend it."""

from uuid import UUID

from jess.commands.scheduling import spans
from jess.commands.scheduling.can_happen import Book
from jess.commands.scheduling.inheritance import Placed
from jess.commands.time_off.off import OffTimes


def lent_by_others(book: Book, off: OffTimes, space_id: UUID) -> tuple[spans.Span, ...]:
    """The hours the other spaces have for work, while they are off: this one may use them then (tech §3.11)."""
    found: list[spans.Span] = []
    for other, times in off.by_space.items():
        if other != space_id:
            found += spans.meeting(book.asked.windows(book.work_windows_of(other)), times)
    return spans.merged(found)


def where_allowed(book: Book, item: Placed, off: OffTimes) -> tuple[spans.Span, ...]:
    """
    Where a window of yours meets the hours of all it depends on, never while its space is off.

    The rules are the solver's to weigh.
    """
    found = spans.without(book.asked.windows(book.every_window), off.of(item.space_id))
    for each in book.asked.theirs(item):
        found = spans.meeting(found, each.spans)
    return found
