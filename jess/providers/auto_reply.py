"""The interface for a mailbox's automatic reply (D207), in Jess's own types (`shared.reply_contract`)."""

from typing import Protocol

from shared.reply_contract import AutoReply


class AutoReplyProvider(Protocol):
    async def read(self) -> AutoReply:
        """As it is now, whoever set it. Raises a `ProviderError`."""
        ...

    async def change(self, reply: AutoReply) -> AutoReply:
        """
        Put this one in its place, and give what the mailbox keeps of it.

        Raises a `WriteError` too. After an `UnreachableError` it may have been changed.
        """
        ...
