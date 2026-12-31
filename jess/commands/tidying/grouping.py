"""What a tidying reads together: each thing that changed with what may be the same beside it, a few at a time."""

from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Group:
    members: tuple[str, ...]
    # Those it settles: looked at, until they change again
    settles: tuple[str, ...]


def grouped(changed: Collection[str], beside: Callable[[str], Sequence[str]], most: int) -> list[Group]:
    """Each of the changed once, with those `beside` it, `most` at a time."""
    found: list[Group] = []
    done: set[str] = set()
    # The one with most beside it first, so that those are read with it, once
    for name in sorted(changed, key=lambda each: (-len(beside(each)), each)):
        if name in done:
            continue
        members = [name, *beside(name)][:most]
        settles = [
            each
            for each in members
            if each == name or (each in changed and each not in done and {*beside(each)} <= {*members})
        ]
        done.update(settles)
        found.append(Group(tuple(members), tuple(settles)))
    return found
