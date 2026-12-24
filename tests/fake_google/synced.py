"""A list Google gives whole once, in pages, then only what changed since a sync token."""

from dataclasses import dataclass, field
from typing import Any

Item = dict[str, Any]


class TokenRefusedError(Exception):
    """A page or sync token that is no longer good, or never was: the list is read whole again."""


@dataclass(frozen=True)
class Page:
    items: list[Item]
    # One of the two: the next page, or, after the last one, where the next read starts from
    next_page: str | None
    next_sync: str | None


@dataclass
class Synced:
    _items: dict[str, tuple[int, Item]] = field(default_factory=dict)
    _version: int = 0
    # Of the sync tokens: those of an older one are refused
    _generation: int = 1

    def put(self, key: str, item: Item) -> Item:
        """Add or replace one, with a new etag."""
        self._version += 1
        held = item | {"etag": f'"{self._version}"'}
        self._items[key] = (self._version, held)
        return held

    def drop(self, key: str) -> None:
        """Remove one without a word to who syncs."""
        del self._items[key]

    def get(self, key: str) -> Item | None:
        return self._items[key][1] if key in self._items else None

    def all(self) -> list[Item]:
        return [item for _, item in self._items.values()]

    def expire_tokens(self) -> None:
        self._generation += 1

    def since(self, token: str) -> list[Item]:
        """What changed since this sync token was given."""
        after = self._read(token)
        return [item for version, item in self._items.values() if version > after]

    def page(self, items: list[Item], size: int, token: str | None) -> Page:
        """A page of these. The sync token at the end is as old as the first page, so no change is missed."""
        number, started = 1, self._version
        if token:
            head, _, rest = token.partition(".")
            number, started = self._number(head.removeprefix("page-")), self._read(rest)
        part = items[(number - 1) * size : number * size]
        sync = f"sync-{self._generation}-{started}"
        if number * size < len(items):
            return Page(part, f"page-{number + 1}.{sync}", None)
        return Page(part, None, sync)

    def _read(self, token: str) -> int:
        name, _, rest = token.partition("-")
        generation, _, version = rest.partition("-")
        if name != "sync" or self._number(generation) != self._generation:
            raise TokenRefusedError
        return self._number(version)

    @staticmethod
    def _number(text: str) -> int:
        if not text.isdecimal():
            raise TokenRefusedError
        return int(text)
