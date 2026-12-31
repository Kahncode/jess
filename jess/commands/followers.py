"""
What keeps up with some tables: run by `jess.commands.layer` at the end of each change set that wrote in one.

For what the engine works out from your rows and keeps beside them, such as the next wake of a routine. It is part of the
change set, and an undo runs it too.
"""

from collections.abc import Awaitable, Callable, Collection, Iterator

from sqlalchemy.ext.asyncio import AsyncSession

type Follower = Callable[[AsyncSession], Awaitable[None]]
_FOLLOWERS: list[tuple[frozenset[str], Follower]] = []


def follow_tables(tables: Collection[str], follower: Follower) -> None:
    """Run `follower` whenever one of these tables was written, in the same transaction."""
    _FOLLOWERS.append((frozenset(tables), follower))


def followers_of(tables: Collection[str]) -> Iterator[Follower]:
    return (follower for of, follower in _FOLLOWERS if not of.isdisjoint(tables))
