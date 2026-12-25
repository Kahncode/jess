"""
The command layer: every write of user data, recorded as a change set, with undo and Activity (tech §2.1, §2.7).

How to write a command: docs/guides/backend.md, Commands.
"""

from jess.commands import (
    accounts,
    backups,
    calendars,
    connections,
    day,
    decisions,
    items,
    objectives,
    onboarding,
    pauses,
    places,
    planning,
    proposals,
    reminders,
    runs,
    scheduling,
    secrets,
    series,
    settings,
    spaces,
    travel,
    updates,
)
from jess.commands.layer import COMMANDS, Actor, Command, CommandError, Done, Executed, NotFoundError, execute
from jess.commands.undo import undo

__all__ = [
    "COMMANDS",
    "Actor",
    "Command",
    "CommandError",
    "Done",
    "Executed",
    "NotFoundError",
    "accounts",
    "backups",
    "calendars",
    "connections",
    "day",
    "decisions",
    "execute",
    "items",
    "objectives",
    "onboarding",
    "pauses",
    "places",
    "planning",
    "proposals",
    "reminders",
    "runs",
    "scheduling",
    "secrets",
    "series",
    "settings",
    "spaces",
    "travel",
    "undo",
    "updates",
]
