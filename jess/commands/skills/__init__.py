"""
Skills as Jess keeps them (tech §4.6): files in `skills/prose/` of the data repository, and what is known of them.

- `files`: which files, and how they are read and written. `recorded`: the files and their rows kept together, what you
  change there by hand, and undo. `shipping`: the skills of a new release, copied, updated, or put together with yours.
- `writing`: the commands that write one, pin one, or use a change that waited. `merging`: two made one.
- `editing`: your own change in the Brain, and going back to a version. `deciding`: one space, locked, brought back.
  `pages`: what the Brain shows of one.
- `uses`: which runs read one, which routines use it, which are parked, and which failed twice in a row.
- `listing`: the index every conversation reads, and finding one by words.
- `relying`: its recorded example, checked before a routine or an effect relies on it.
- `fixing`: the run that mends one that failed twice. `tries`: which fixes didn't help, and which you took back.
  `not_mended`: the card after three. `asking`: the card before a routine runs with one that still fails.

As built: docs/as-built/skills.md.
"""

from jess.commands.skills import asking, deciding, editing, fixing, merging, not_mended, writing

__all__ = ["asking", "deciding", "editing", "fixing", "merging", "not_mended", "writing"]
