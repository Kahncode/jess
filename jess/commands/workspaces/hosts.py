"""
The services code may reach from a run that has any of Jess's tools (D167): those you allowed, once each for all code.

Giving a key is a yes too: for the hosts it is for. Never those of a key Jess itself uses.
"""

import uuid
from collections.abc import Collection
from typing import Self
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.layer import Command, Done
from jess.db.secret_models import SecretRow
from jess.db.user import require_user
from jess.db.workspace_models import CodeHost
from shared.maps_contract import MAPS_CONNECTION
from shared.mcp_contract import MCP_PREFIX
from shared.models_contract import MODELS_CONNECTION
from shared.secrets_contract import Host, Kind

_JESS_S_OWN = (MODELS_CONNECTION, MAPS_CONNECTION)


class CodeKey(BaseModel):
    """A key code may use without seeing it."""

    key_id: UUID
    name: str
    hosts: list[str]


class AllowHost(Command[None]):
    command = "code.allow_host"
    only_yours = True
    host: Host

    async def apply(self, session: AsyncSession) -> Done[None]:
        values = {"id": uuid.uuid7(), "user_id": await require_user(session), "host": self.host}
        await session.execute(insert(CodeHost).values(**values).on_conflict_do_nothing())
        return Done(f"Let code reach {self.host}", None)

    @classmethod
    async def example(cls, session: AsyncSession) -> Self:  # noqa: ARG003
        return cls(host="api.example.com")


async def code_keys(session: AsyncSession) -> list[tuple[CodeKey, str]]:
    """Each with its connection, as the vault names it."""
    query = select(SecretRow).where(
        SecretRow.kind.in_((Kind.API_KEY, Kind.BOT_TOKEN)),
        SecretRow.connection.not_in(_JESS_S_OWN),
        # A server's is for its tools, whose actions ask: code never gets it
        SecretRow.connection.not_like(f"{MCP_PREFIX}%"),
        SecretRow.missing_since.is_(None),
    )
    rows = (await session.execute(query.order_by(SecretRow.name, SecretRow.id))).scalars()
    return [(CodeKey(key_id=each.id, name=each.name, hosts=each.allowed_hosts), each.connection) for each in rows]


async def allowed_hosts(session: AsyncSession) -> set[str]:
    yours = set((await session.execute(select(CodeHost.host))).scalars())
    return yours | {host for key, _ in await code_keys(session) for host in key.hosts}


async def not_allowed(session: AsyncSession, hosts: Collection[str]) -> list[str]:
    return sorted(set(hosts) - await allowed_hosts(session))
