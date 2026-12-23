"""
Conditions (features §8, tech §3.3): cheap checks in code, which wake Jess only when they come true.

- `registry`: register a check: its name, how often it runs, and the code that returns `{fire, state}`.
- `checks`: the first checks: an item's status changed, a time passed.
- `specs`: a condition as a command gives it, with its deadline; `setting`: writing one, with its first state.
- `polling`: claiming a condition's wake, checking it, and firing it once, on itself or its deadline.

Nothing is imported here: an item's creation reads `specs`, which must not load the rest (`jess.commands.reminders`
imports it all).
"""
