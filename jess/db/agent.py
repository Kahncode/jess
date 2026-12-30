"""
The agent a transaction acts for (tech §1.20): one of yours, let in with a key.

Entering narrows the transaction twice, whatever code runs in it: the database shows it the items of the key's spaces
alone (the policy `agent_spaces` on `items`), and the command layer takes only the commands its rights open
(`jess.commands.layer`), recorded as the key's.
"""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

_KEY = "jess.agent"
SPACES_SETTING = "jess.agent_spaces"


@dataclass(frozen=True)
class Agent:
    key_id: UUID
    name: str
    can_read: bool
    can_add: bool
    can_update: bool
    trusted: bool
    space_ids: tuple[UUID, ...]


async def enter_as_agent(session: AsyncSession, agent: Agent) -> None:
    """Until the transaction ends. Never left: what follows in it is the agent's too."""
    if agent_of(session) is not None:
        msg = "The transaction acts for an agent already"
        raise RuntimeError(msg)
    # An array of none, for a key whose spaces are gone, is not the same as no agent
    spaces = "{" + ",".join(str(each) for each in agent.space_ids) + "}"
    await session.execute(text("SELECT set_config(:name, :value, true)"), {"name": SPACES_SETTING, "value": spaces})
    session.info[_KEY] = agent


def agent_of(session: AsyncSession) -> Agent | None:
    return session.info.get(_KEY)
