"""
The Google adapter (tech §5.1): Google's REST APIs, behind Jess's own interfaces.

- `answers`: a Google answer read as its content, or as one of Jess's typed problems.
- `calendars`: the Calendar API's calendar list.
- `events`: its events, whole or what changed.

Only `jess.providers.registry` imports it.
"""
