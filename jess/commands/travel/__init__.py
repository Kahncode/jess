"""
Getting from one place to another (features §7; tech §3.7): how long, which way, and the travel in your calendar.

- `rules`: how you get around, and the buffers, yours to change.
- `memory`: the answers of Google Maps, for a few minutes and in this process alone: its terms let none be stored.
- `times`: how long a trip takes by one mode, or that it isn't known, and why. Never a guess.
- `choosing`: the way you would go by your rules, with the reason.
- `physical`: whether an event's place is somewhere to go. `stops`: what you have to go to, events and planned blocks.
- `between`: from which place to which, each day. `working_out`: when each of these trips is, and how.
- `rows`: each trip as it is kept, and the command that writes them. `writing`: with their events in your calendars.
- `situation`: what there is to do. `following`: the job that does it, after a sync or a plan.
- `yours`: the trips you moved or deleted in Google. `changing`: one trip by another mode. `views`: as screens show them.
"""

from jess.commands.travel import changing, choosing, following, memory, rows, rules, times, yours

__all__ = ["changing", "choosing", "following", "memory", "rows", "rules", "times", "yours"]
