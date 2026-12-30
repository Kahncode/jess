"""
The agent a transaction acts for (tech §1.20): one of yours, let in with a key.

Entering narrows the transaction twice, whatever code runs in it: the database shows it the items of the key's spaces
alone (the policies `agent_spaces`), and the command layer takes only the commands its rights open
(`jess.commands.layer`), recorded as the key's. A run of an agent's chat is narrowed to the same spaces, without being the agent: Jess acts there.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from jess.db.agent_models import AgentKeyRow
from jess.db.fencing import RunStoppedError

_KEY = "jess.agent"
SPACES_SETTING = "jess.agent_spaces"


@dataclass(frozen=True)
class Agent:
    key_id: UUID
    name: str
    can_read: bool
    can_add: bool
    can_update: bool
    can_talk: bool
    trusted: bool
    space_ids: tuple[UUID, ...]


@dataclass(frozen=True)
class OfAgent:
    """Whose chat a run is of: an agent's, whoever wrote what it answers."""

    key_id: UUID
    # It answers the agent, not you
    asks: bool


async def limit_to_key(session: AsyncSession, of: OfAgent, *, at_work: bool) -> None:
    """
    Show a run's transaction what is in the key's spaces alone, those it has now, also when you write in the chat.

    `at_work`: it does something of the run's, which ends once the agent may no longer talk.
    """
    query = select(AgentKeyRow).where(AgentKeyRow.id == of.key_id).execution_options(populate_existing=True)
    key = (await session.execute(query)).scalar_one()
    if at_work and of.asks and not may_talk(key):
        raise RunStoppedError
    await _show_only(session, key.space_ids)


def may_talk(key: AgentKeyRow) -> bool:
    ended = key.ends_at is not None and key.ends_at <= datetime.now(UTC)
    return key.can_talk and key.removed_at is None and not ended


async def _show_only(session: AsyncSession, space_ids: Iterable[UUID]) -> None:
    # An array of none, for a key whose spaces are gone, is not the same as no agent
    spaces = "{" + ",".join(str(each) for each in space_ids) + "}"
    await session.execute(text("SELECT set_config(:name, :value, true)"), {"name": SPACES_SETTING, "value": spaces})


async def enter_as_agent(session: AsyncSession, agent: Agent) -> None:
    """Until the transaction ends. Never left: what follows in it is the agent's too."""
    if agent_of(session) is not None:
        msg = "The transaction acts for an agent already"
        raise RuntimeError(msg)
    await _show_only(session, agent.space_ids)
    session.info[_KEY] = agent


def agent_of(session: AsyncSession) -> Agent | None:
    return session.info.get(_KEY)
