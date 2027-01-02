"""
The script library as Jess keeps it (tech §4.6): its files in `skills/` of the data repository, and what is known of them.

- `files`: which files, and how they are read and written. `recorded`: the files, the rows that record their versions
  and the commits, kept together; what you change there by hand.
- `changing`: a change with its checks, and the command that keeps it. `drafts`, `using_drafts`: changes that wait.
- `own_changes`: what Jess changed by itself, in plain words. `waiting`: the Inbox card of each change that waits.
- `editing`: your own change in the Brain. `decided`: one space, pinned, locked. `pages`: what the Brain shows of one,
  and `used_by`, who uses it.
- `services`: the hosts scripts wait for, the card for each, and taking one back.
- `ran`: the row of `runs` that a run of a script leaves. `listing`: which scripts there are, the index every conversation reads, and what each one's runs came to.

- `installing`, `published`: the packages scripts need, got from the package index, and the rules they are held to.

What checks them: `jess.library`. As built: docs/as-built/scripts.md.
"""

from jess.commands.library import changing, decided, drafts, editing, services, waiting

__all__ = ["changing", "decided", "drafts", "editing", "services", "waiting"]
