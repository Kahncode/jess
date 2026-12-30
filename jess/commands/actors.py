"""Who acts in a command, and what another agent of yours may do with its key (tech §1.20)."""

from enum import StrEnum

from sqlalchemy.ext.asyncio import AsyncSession

from jess.commands.refused import NotForAgentsError
from jess.db.agent import Agent, agent_of


class Actor(StrEnum):
    YOU = "you"
    JESS = "jess"
    SYSTEM = "system"
    # Another agent of yours, with its key (`jess.db.agent`)
    AGENT = "agent"


class AgentsRight(StrEnum):
    ADD = "add"
    UPDATE = "update"
    # Jess's own question about what an agent added, asked as it adds it or opens it again
    ASK_YOU = "ask_you"

    def is_of(self, agent: Agent) -> bool:
        return {"add": agent.can_add, "update": agent.can_update, "ask_you": agent.can_add or agent.can_update}[self]


def check_agent(session: AsyncSession, actor: Actor, right: AgentsRight | None, command: str | None) -> None:
    """In an agent's transaction: refuse all but the commands its key's rights open, each as the key's own."""
    agent = agent_of(session)
    if agent is None:
        if actor is Actor.AGENT:
            msg = "Only the transaction of an agent writes as one"
            raise RuntimeError(msg)
        return
    # Its question to you is Jess's own; all else is the agent's
    as_itself = (actor is Actor.AGENT) != (right is AgentsRight.ASK_YOU)
    if right is None or not right.is_of(agent) or not as_itself:
        raise NotForAgentsError(command)
