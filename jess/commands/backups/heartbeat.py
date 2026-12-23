"""
The outside heartbeat's addresses, as a secret to bring back (tech §1.15, §6.1).

`secrets` alone holds them and sends both signs: "I am running" when the worker asks (`jess.worker.heartbeat`), "backups
reach the bucket" by itself after each copy.
"""

from uuid import UUID

from jess.commands.secrets.client import SecretNotFoundError, SecretsClient
from jess.commands.secrets.inventory import SecretView
from jess.commands.secrets.reconnect import register_test

# The connection of the addresses, as `secrets` saves them (`jess_secrets.heartbeat`)
CONNECTION = "heartbeat"


async def heartbeat_works(client: SecretsClient, user: UUID, secret: SecretView) -> bool:
    """The test call: `secrets` saves the addresses only once a ping to each arrived, so those it holds work."""
    try:
        return (await client.heartbeat(user)).secret_id == secret.id
    except SecretNotFoundError:
        return False


register_test(CONNECTION, heartbeat_works)
