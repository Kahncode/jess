"""
How many runs at once: background work gets half of the places, so a chat always finds one (tech §1.8).

A browser takes up to a gigabyte for minutes, so it has one place of its own and none of theirs.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

FEWEST = 2


class Places:
    def __init__(self, most: int) -> None:
        if most < FEWEST:
            msg = f"JESS_SANDBOX_RUNS is {most}: at least {FEWEST}, one kept for a chat"
            raise ValueError(msg)
        self._most, self._background = most, most // 2
        self._chats, self._others, self._chats_waiting = 0, 0, 0
        self._changed = asyncio.Condition()
        self._browser = asyncio.Lock()

    @property
    def idle(self) -> bool:
        return self._chats + self._others == 0 and not self._browser.locked()

    @asynccontextmanager
    async def one(self, *, for_chat: bool, browser: bool = False) -> AsyncIterator[None]:
        """Waits for a place. A chat goes before background work that waits too."""
        if browser:
            async with self._browser:
                yield
            return
        await self._take(for_chat=for_chat)
        try:
            yield
        finally:
            if for_chat:
                self._chats -= 1
            else:
                self._others -= 1
            async with self._changed:
                self._changed.notify_all()

    async def _take(self, *, for_chat: bool) -> None:
        async with self._changed:
            if not for_chat:
                await self._changed.wait_for(self._room_beside_chats)
                self._others += 1
                return
            self._chats_waiting += 1
            try:
                await self._changed.wait_for(lambda: self._chats + self._others < self._most)
                self._chats += 1
            finally:
                self._chats_waiting -= 1
                self._changed.notify_all()

    def _room_beside_chats(self) -> bool:
        free = self._most - self._chats - self._others
        return self._others < self._background and free > self._chats_waiting
