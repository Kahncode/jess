"""
How you write (features §14, tech §5.1, D145): a page of yours, with a part for each place and audience.

- `page`: its text and its parts. `kept`: its file in the data repository, with its history and its undo.
- `commands`: yours, which change it. No run may: `write_page` refuses one, whatever asks.
- `picking`, `choosing`: the parts for a text. `recipient`: whom it is for, and your last emails to them alone.
- `drafting`: `how_to_write`, the one function for everything written in your name.
- `reading_run`, with `sampling`, `languages` and `seen`: what emails you sent show, without what they are about (`facts`).
- `interviews`: the interview, and what it asked; `so_far`: what it gathered, for its panel. `proposing`: the card with what it would change.
- `corrections`: what you changed in 3 drafts, offered once as a line.
"""

from jess.commands.writing import commands, corrections, drafting, interviews, kept, proposing, reading_run

__all__ = ["commands", "corrections", "drafting", "interviews", "kept", "proposing", "reading_run"]
