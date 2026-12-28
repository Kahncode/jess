"""Jess's calls to `secrets` about notifications (tech §3.12): the key a device subscribes with, and sending one."""

from uuid import UUID

from jess.commands.secrets.calling import SecretsCalls
from shared.push_contract import PushKey, PushResult, PushSent, SendPush

# Longer than `secrets` waits for a push service
_SEND_SECONDS = 20


class PushCalls(SecretsCalls):
    async def push_key(self, user: UUID) -> str:
        """The public half of the key that signs your notifications: the other half never leaves `secrets`."""
        return PushKey.model_validate_json(await self._call("GET", f"/push/key?user={user}")).key

    async def send_push(self, asked: SendPush) -> PushResult:
        """Send one device a notification. AddressNotAllowedError: its address isn't a known push service's."""
        answer = await self._call("POST", "/push", body=asked.model_dump_json(), wait=_SEND_SECONDS)
        return PushSent.model_validate_json(answer).result
