"""
Which parts of the page a text gets (features §14, D145): the one for everywhere, then the closest to where it goes.

Code picks it by channel, account and person. When a part is for an audience in words, such as "friends", code can't
tell whether someone is one: those parts come back as `maybe`, for a typed answer among them (`choosing`).
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from uuid import UUID

from jess.commands.people.views import Channel
from jess.commands.writing.page import Part


@dataclass(frozen=True)
class Place:
    """Where a text goes, and to whom, as far as code knows."""

    channel: Channel
    connection_id: UUID | None = None
    person_id: UUID | None = None
    company_id: UUID | None = None


@dataclass(frozen=True)
class Closest:
    # The part to use, unless one of `maybe` is for them
    part: Part | None
    maybe: tuple[Part, ...] = ()


def closest(parts: Sequence[Part], to: Place) -> Closest:
    """`parts`: without the one for everywhere."""
    fitting = [each for each in parts if each.channel in {None, to.channel} and _of_account(each, to)]
    if named := [each for each in fitting if _names(each, to)]:
        return Closest(_first(named, lambda each: (to.person_id in each.people, *_place(each))))
    for_anyone = [each for each in fitting if not each.audience and not each.names_someone]
    maybe = [each for each in fitting if each.audience]
    maybe.sort(key=_place, reverse=True)
    return Closest(_first(for_anyone, _place), tuple(maybe))


def _of_account(part: Part, to: Place) -> bool:
    return part.connection_id is None or part.connection_id == to.connection_id


def _names(part: Part, to: Place) -> bool:
    return to.person_id in part.people or to.company_id in part.companies


def _place(part: Part) -> tuple[bool, ...]:
    """An account says more than a channel."""
    return part.connection_id is not None, part.channel is not None


def _first(parts: Sequence[Part], close: Callable[[Part], tuple[bool, ...]]) -> Part | None:
    """The closest; of two as close, the first on the page."""
    return max(parts, key=close, default=None)
