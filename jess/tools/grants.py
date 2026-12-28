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

# A try of a part changes nothing (features §10): only what reads. Named one by one, so that a new tool isn't given, and
# one that keeps something of its own without a command, such as the times it offered, isn't either
_IN_A_TRY = frozenset(
    {
        "brain_read",
        "brain_search",
        "calendar_read",
        "days_read",
        "items_read",
        "items_search",
        "labels_list",
        "people_find",
        "people_history",
        "plan_read",
        "read_source",
        "rituals_read",
        "rules_read",
        "search_sources",
        "settings_read",
        "spaces_list",
    }
)


def grants_for(kind: RunKind, trigger: str) -> frozenset[str]:
    """The names of the tools such a run gets, for `NewRun.grants`. Only an agent's run has any."""
    if kind is not RunKind.AGENT:
        return frozenset()
    if trigger == "ritual_try":
        return _IN_A_TRY
    purpose = _BY_TRIGGER[trigger]
    return frozenset(name for name, each in TOOLS.items() if purpose in each.given_to)


def offered(held: HeldRun) -> list[Tool]:
    """All the model sees, in one order, so that what it is told stays the same from one turn to the next."""
    return [TOOLS[name] for name in sorted(held.grants) if name in TOOLS]
