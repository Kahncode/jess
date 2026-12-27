"""
Sources (features §5b, tech §2.9): the files you add, kept as they are, read to text, and found again by what they say.

- `files`: their files, named by their content, and the copies in the backups. `keeping`: the two kept in step.
- `views`: a source as the API and the tools show it, and reading them. `search`: finding a passage by its words.
- `adding`, `deleting`: once for the same content, and for good.
- `queueing`, `reading_run`, `passages`: the job that has one read, the run that does, and its text cut in passages.
"""

from jess.commands.sources import adding, deleting, files, keeping, passages, queueing, reading_run, search, views

__all__ = ["adding", "deleting", "files", "keeping", "passages", "queueing", "reading_run", "search", "views"]
