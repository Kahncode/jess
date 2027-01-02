"""
Your trips (features §7b, tech §3.10): found in your calendars or said in a chat, and yours only once you said yes.

- `commands`: adds, changes and removes one. `cards` and `device` ask you.
- `travels`: what the events of a trip say of it. Pure.
- `finding`, `look_run` and `routine`: trips found in your calendars.
- `projects`: what a trip is kept under. `waiting`, `placing` and `wait_run`: the tasks that wait until you are home.
- `ticks`: one of them, from the trip's page. `pages`: a trip as its page and its card show it.
- `following`: a trip whose flights move, after each sync.
- `moving`: what follows your time zone, moved when it changes. The zone itself is `jess.commands.zones`.
"""

from jess.commands.trips import (
    cards,
    commands,
    device,
    following,
    look_run,
    moving,
    placing,
    routine,
    ticks,
    wait_run,
    waiting,
)

__all__ = [
    "cards",
    "commands",
    "device",
    "following",
    "look_run",
    "moving",
    "placing",
    "routine",
    "ticks",
    "wait_run",
    "waiting",
]
