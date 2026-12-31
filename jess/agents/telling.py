"""What a run in the background says between its steps, kept as where it is."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import override

from jess.agents.loop import Watcher
from jess.db.plain import plain
from jess.outside.markers import unmarked

_LINE = 200


@dataclass
class Telling(Watcher):
    """`tell` is given where it is, from the first line, and what it has so far, from the rest."""

    tell: Callable[[str, str], Awaitable[None]]
    _said: str = ""

    @override
    async def said(self, words: str) -> None:
        self._said += words

    @override
    async def took_back(self) -> None:
        self._said = ""

    @override
    async def wrote(self) -> None:
        line, _, rest = unmarked(plain(self._said)).strip().partition("\n")
        self._said = ""
        if line:
            await self.tell(line[:_LINE], rest.strip())
