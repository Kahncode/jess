"""The interface for contacts. For now it only says whether they can be read: the test call of the setup (tech §5.6)."""

from typing import Protocol


class ContactsProvider(Protocol):
    async def try_reading(self) -> None:
        """Ask for the least there is, and keep nothing of it. Raises a `ProviderError`."""
        ...
