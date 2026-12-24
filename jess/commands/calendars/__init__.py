"""
The copy of your calendars and your busy time (tech §2.3, D68), and what Jess writes there (tech §3.6, §5.1).

- `reading`: reads an account's calendars and their events, whole or what changed. No database.
- `saving`: brings the copy in line with what was read, and says whose words an event holds.
- `syncing`: both, for one account or several, one sync at a time for each.
- `polling`: the job that syncs each account every minute or two.
- `busy`: your busy time, the one thing planning uses. It refuses rather than leave a calendar out.
- `days`: whole days as times, in your time zone.
- `markers`: the change marker of the routines that read calendars.
- `event_checks`: the conditions on an event: it ended, or changed.
- `views`: events and the calendars' health, as the API gives them.

No command writes the copy: it follows the provider, and undoing a sync would make it wrong (D77).

- `jess_calendar`: the calendar of Jess's own, found again or made.
- `writing`: a set of events written, all or none, with the command that records them; `writes` is what it takes and
  answers, `events` one event brought to what it is to say, `journal` what was under way.
- `undoing`: undo, for a change set that wrote events too.
- `settling`: the job that checks the writes that were cut short.
- `trying`: the test calls of a connection's writes.
- `commands`: the calendar kept as Jess's, and each block's event.
"""

from jess.commands.calendars import (
    busy,
    commands,
    event_checks,
    jess_calendar,
    markers,
    polling,
    reading,
    saving,
    settling,
    syncing,
    trying,
    undoing,
    views,
    writing,
)

__all__ = [
    "busy",
    "commands",
    "event_checks",
    "jess_calendar",
    "markers",
    "polling",
    "reading",
    "saving",
    "settling",
    "syncing",
    "trying",
    "undoing",
    "views",
    "writing",
]
