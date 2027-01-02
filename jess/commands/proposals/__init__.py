"""
What a run may only propose, as an approval you tap.

A change to your settings, your scheduling rules, your routines, your trips (D93) or when a person can be reached, or, once it read someone else's
words, to a fact or the core facts (D136).

- `asking`: raises the card, once for each matter. `settings`, `rules`, `routines`, `people`, `trips` and `brain`: the exact change each yes
  makes, with what was there when Jess asked: a card about something that changed since is refused, and nothing changes.
- `time_off`: what is still fine while you are off, with three days as the planner would make them.
- `own_words`: a planning rule in your own words, with a week of yours it changes.
- `workspaces`: a service code may reach, and more disk for the files it works on.
"""

from jess.commands.proposals import (
    asking,
    brain,
    own_words,
    people,
    routines,
    rules,
    settings,
    time_off,
    trips,
    workspaces,
)

__all__ = ["asking", "brain", "own_words", "people", "routines", "rules", "settings", "time_off", "trips", "workspaces"]
