"""
The brain (features §16, tech §6.2): linked Markdown pages in `brain/` of the data repository, written by you and by Jess.

- `known`: a fact's line, and how Jess knows it. `page`: a page's text, the only module that knows its format.
- `paths`: which paths are pages, and where links lead. `files`: the files, never outside `brain/`.
- `recorded`: the files, the rows that record their versions and the commits, kept together.
- `pages` and `facts`: the commands. `read`: what the app reads.

As built: docs/as-built/brain.md.
"""

from jess.commands.brain import facts, pages

__all__ = ["facts", "pages"]
