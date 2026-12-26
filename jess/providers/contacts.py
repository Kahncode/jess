"""
The interface for contacts, read only (tech §5.1).

Nothing found is stored but what you pick, and of someone you wrote to, their name and which of the addresses you wrote
to are theirs.

Every name and address is someone else's words, to show as text (tech §1.3).
"""

from dataclasses import dataclass
from typing import Protocol

from jess.providers.events import PLACE_LENGTH

ADDRESS_LENGTH = PLACE_LENGTH
CONTACT_NAME_LENGTH = 500


@dataclass(frozen=True)
class Contact:
    # At its provider
    external_id: str
    name: str
    emails: tuple[str, ...]
    # Postal addresses, each on one line
    addresses: tuple[str, ...]


class ContactsProvider(Protocol):
    async def try_reading(self) -> None:
        """Ask for the least there is, and keep nothing of it. Raises a `ProviderError`."""
        ...

    async def everyone(self) -> tuple[Contact, ...]:
        """Every contact with an email address: names and those alone. Raises a `ProviderError`."""
        ...

    async def find(self, name: str) -> tuple[Contact, ...]:
        """
        The contacts whose name begins so, the best first. Raises a `ProviderError`.

        None for an empty name, which only gets the provider ready: ask it once before the first search.
        """
        ...
