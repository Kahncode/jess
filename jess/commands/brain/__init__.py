"""
The brain (features §16, tech §6.2): linked Markdown pages in `brain/` of the data repository, written by you and by Jess.

- `known`: a fact's line, and how Jess knows it. `page`: a page's text, the only module that knows its format.
- `paths`: which paths are pages, and where links lead. `files`: the files, never outside `brain/`.
- `marks`: the parts of a page you marked for Jess, the only ones a run writes in on such a page.
- `recorded`: the files, the rows that record their versions and the commits, kept together.
- `search`: finding pages, with GBrain's `index` or by the words in the files. `command`: the same from a terminal.
- `pages` and `facts`: the commands. `read`: what the app reads.
- `merging`: two pages that become one. `conflicts` and `choosing`: two facts that contradict each other, and your answer.
- `in_runs`: what a run may write, and how sure Jess is of it; `provenance`: where such a fact comes from. `keeping`: a
  fact kept once, on its page. `loaded`: a page as a run reads it, and whose words it holds. `core`: the core facts.

As built: docs/as-built/brain.md.
"""

from jess.commands.brain import choosing, facts, pages

__all__ = ["choosing", "facts", "pages"]
