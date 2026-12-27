"""
A run's tools, built by code from what kind of run it is (tech §1.4): the first of the checks on a tool.

What is granted is kept with the run, and `jess.tools.executor` checks each call against it.
"""

from jess.commands.runs.leases import HeldRun, RunKind
from jess.tools.registry import TOOLS, GivenTo, Tool

_BY_TRIGGER = {
    "chat": GivenTo.CHAT,
    "wake": GivenTo.ROUTINE,
    "test_fire": GivenTo.ROUTINE,
    "background": GivenTo.BACKGROUND,
    "ritual": GivenTo.RITUAL,
    # No trigger of its own: a chat's turn
    "interview": GivenTo.INTERVIEW,
    "run": GivenTo.SUB_RUN,
}


def grants_for(kind: RunKind, trigger: str) -> frozenset[str]:
    """The names of the tools such a run gets, for `NewRun.grants`. Only an agent's run has any."""
    if kind is not RunKind.AGENT:
        return frozenset()
    purpose = _BY_TRIGGER[trigger]
    return frozenset(name for name, each in TOOLS.items() if purpose in each.given_to)


def offered(held: HeldRun) -> list[Tool]:
    """All the model sees, in one order, so that what it is told stays the same from one turn to the next."""
    return [TOOLS[name] for name in sorted(held.grants) if name in TOOLS]
