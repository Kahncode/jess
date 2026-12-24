"""
The outside heartbeat's setup (tech §1.15, D82).

`secrets` alone keeps the two addresses and sends both signs: "I am running" when the worker asks
(`jess.worker.heartbeat`), "backups reach the bucket" by itself after each copy.
"""

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Actor, record_entry
from jess.commands.secrets.client import SecretsClient
from jess.db.pause import refuse_while_read_only
from shared.heartbeat_contract import Heartbeat


async def save_heartbeat(session: AsyncSession, client: SecretsClient, addresses: Heartbeat) -> None:
    """Have `secrets` test and save them. HeartbeatRefusedError: a ping didn't arrive, and nothing changed."""
    await refuse_while_read_only(session)
    await client.save_heartbeat(addresses)
    await record_entry(session, actor=Actor.YOU, summary="Set the heartbeat's addresses")
