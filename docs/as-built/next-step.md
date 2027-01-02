# The next step

`next_step` of an open item with something under it, whatever its preset, in lists and on its page
([features §3](../spec/features/01-items-and-spaces.md), [tech §2.2](../spec/technical/02-data.md), D123;
`jess/commands/items/next_step.py`). Worked out when read, never stored, in three queries for any number of items.

- **The step:** of the open items under it with nothing open under them, the first by its next planned time, then by
  priority, then the oldest, so each read gives the same one. Never one that waits, is set aside, isn't confirmed yet or
  comes after something unfinished, nor one inside such an item, unless what that item comes after is inside it too.
  It comes with that time, if it has one; on the same
  day, a time comes before a day alone.
- **None now** (`state`): `waiting`, with whom, whoever to chase first first; else `blocked`, with what it comes after;
  else `set_aside`; else `none`: nothing is left and it isn't done, or what is left isn't confirmed yet.
- **On screen:** the line "Next:" in Projects and on the item's page ([front end](web-plan.md#projects)).
- **For a run,** the step and those waited on are sources of what it read (`jess/tools/loaded.py`), so someone else's
  words in them taint it.
- **Tests:** `tests/test_next_step.py`, `tests/test_item_lists.py` (the number of queries).
