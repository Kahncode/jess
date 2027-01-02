"""
A run's tools, built by code from what kind of run it is (tech §1.4): the first of the checks on a tool.

What is granted is kept with the run, and `jess.tools.executor` checks each call against it.
"""

from jess.commands.runs.leases import HeldRun, RunKind
from jess.tools.registry import (
    EVERY_RUN,
    NOT_SUB_RUNS,
    RESEARCHERS,
    SERVICE_ACTIONS,
    SERVICE_READS,
    SERVICE_SEARCH,
    TOOLS,
    GivenTo,
    Tool,
)

_BY_TRIGGER = {
    "chat": GivenTo.CHAT,
    "wake": GivenTo.ROUTINE,
    "test_fire": GivenTo.ROUTINE,
    "background": GivenTo.BACKGROUND,
    "routine_part": GivenTo.ROUTINE_PART,
    # No trigger of its own: a chat's turn
    "interview": GivenTo.INTERVIEW,
    "run": GivenTo.SUB_RUN,
    # No trigger of its own either: a sub-run
    "researcher": GivenTo.RESEARCHER,
    # Nor this one: a run of the background
    "import": GivenTo.IMPORT,
    "import_app": GivenTo.IMPORT_APP,
    # Nor this one: it starts once you said yes, and has nothing but that
    "website": GivenTo.WEBSITE,
}

# A try of a part changes nothing (features §10): only what reads. Named one by one, so that a new tool isn't given, and
# one that keeps something of its own without a command, such as the times it offered, isn't either
_IN_A_TRY = frozenset(
    {
        "brain_read",
        "brain_search",
        "calendar_read",
        "days_read",
        "drive_find",
        "drive_read",
        "holidays_read",
        "items_read",
        "items_search",
        "labels_list",
        "people_find",
        "people_history",
        "plan_read",
        "project_files_list",
        "project_files_read",
        "read_source",
        "routines_read",
        "rules_read",
        "search_sources",
        "settings_read",
        "spaces_list",
        "time_off_read",
        "trips_read",
    }
)

# In a chat of another agent, only what stays in the spaces of its key (tech §1.20), so named one by one too. Not the
# brain, the days, the labels or the scripts, which are in no space, nor what changes how you live with Jess
_IN_AN_AGENTS_CHAT = frozenset(
    {
        "ask_user",
        "calendar_read",
        "event_cancel",
        "event_change",
        "event_create",
        "event_invite",
        "event_move",
        "event_remove_guests",
        "items_read",
        "items_search",
        "mail_find",
        "mail_write",
        "read_source",
        "search_sources",
        "services_find",
        "spaces_list",
        "web_research",
        SERVICE_READS,
        SERVICE_ACTIONS,
    }
)
_YOURS_THERE = frozenset(
    {
        "items_bring_back",
        "items_change",
        "items_complete",
        "items_create",
        "items_drop",
        "items_set_aside",
        "items_wait",
        "items_write_notes",
    }
)


def grants_for(kind: RunKind, trigger: str) -> frozenset[str]:
    """The names of the tools such a run gets, for `NewRun.grants`. Only an agent's run has any."""
    if kind is not RunKind.AGENT:
        return frozenset()
    if trigger == "notes_finder":
        # No trigger of its own: a sub-run, which looks in one connected service alone
        return frozenset({"services_find", SERVICE_READS})
    if trigger == "part_try":
        return _IN_A_TRY
    if trigger == "agents_chat":
        # You write there: what you ask for is yours
        return _IN_AN_AGENTS_CHAT | _YOURS_THERE
    if trigger == "agent":
        own = {name for name, each in TOOLS.items() if GivenTo.AGENT in each.given_to}
        return _IN_AN_AGENTS_CHAT | own
    purpose = _BY_TRIGGER[trigger]
    services = {SERVICE_READS: EVERY_RUN, SERVICE_ACTIONS: NOT_SUB_RUNS, SERVICE_SEARCH: RESEARCHERS}
    given = {name: each.given_to for name, each in TOOLS.items()} | services
    return frozenset(name for name, given_to in given.items() if purpose in given_to)


def offered(held: HeldRun) -> list[Tool]:
    """All of Jess's own that the model sees, in one order, so that what it is told stays the same from one turn to the next."""
    return [TOOLS[name] for name in sorted(held.grants) if name in TOOLS and not TOOLS[name].only_in_scripts]
