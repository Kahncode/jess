"""Whose key a token is, asked at each request: one removed, replaced or ended opens nothing from the next one on."""

import hashlib
import secrets
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.agent_keys.views import get_key
from jess.db.agent import Agent, enter_as_agent
from jess.db.agent_models import AgentKeyRow
from jess.db.user import set_user

# So that a scan for secrets, or you, can tell what it is
PREFIX = "jess_"
_TOKEN_BYTES = 32


def new_token() -> str:
    return PREFIX + secrets.token_urlsafe(_TOKEN_BYTES)


def hash_of(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def agent_with(key: AgentKeyRow) -> Agent:
    rights = key.can_read, key.can_add, key.can_update, key.can_talk
    return Agent(key.id, key.name, *rights, trusted=key.trusted, space_ids=tuple(key.space_ids))


async def let_in(session: AsyncSession, token: str) -> tuple[UUID, Agent] | None:
    """Make this transaction the agent's, for its user. None: the token opens nothing."""
    if not token.startswith(PREFIX):
        return None
    found = await session.execute(text("SELECT key_id, user_id FROM jess_agent_key(:hash)"), {"hash": hash_of(token)})
    if (row := found.first()) is None:
        return None
    await set_user(session, row.user_id)
    key = await get_key(session, row.key_id)
    agent = agent_with(key)
    await enter_as_agent(session, agent)
    return row.user_id, agent
