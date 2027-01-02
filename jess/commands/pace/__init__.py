"""
How long things take, and how much gets done (features §9c; tech §3.8, §3.9; D201, D202). Statistics alone, no model.

- `changes`: a block you moved, made longer or split, noted by the command that changes it.
- `happened`, `keeping`: what happened to each finished task, and on each past day, kept as rows each night.
- `leaning`, `ratios`, `amounts`: what is learned from them, pure: how long things take, and how much fits in a day.
- `learning`: the routine that does both each night, and the days left out.
- `reading`: what was learned, for a plan, an item and the API.

`learning` is imported by `jess.commands`, not here: what notes a change is needed before the routines are there.
"""
