"""
The copy of your calendars and your busy time (tech §2.3, D68).

- `reading`: reads an account's calendars and their events, whole or what changed. No database.
- `saving`: brings the copy in line with what was read, and says whose words an event holds.
- `syncing`: both, for one account or several, one sync at a time for each.
- `polling`: the job that syncs each account every minute or two.
- `busy`: your busy time, the one thing planning uses. It refuses rather than leave a calendar out.
- `days`: whole days as times, in your time zone.
- `views`: events and the calendars' health, as the API gives them.

No command writes the copy: it follows the provider, and undoing a sync would make it wrong (D77).
"""

from jess.commands.calendars import busy, polling, reading, saving, syncing, views

__all__ = ["busy", "polling", "reading", "saving", "syncing", "views"]
