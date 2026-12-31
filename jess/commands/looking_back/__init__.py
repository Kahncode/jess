"""
Looking back on work once it is over (features §2, tech §4.6, D164): one change at most to a skill or a script.

- `signs`: whether there is anything to learn, by code alone: you corrected it, something failed then worked, or it took
  10 tool calls. Nothing else costs anything.
- `quiet`: the job that waits until nothing happened for a while, once for a chat or a run.
- `material`: what the model reads. `lesson`: the one typed answer, and how it is kept.

Off in your settings, none of it runs. It is a run of its own kind, which no look back, offer or repair follows.
As built: docs/as-built/learning.md.
"""

from jess.commands.looking_back import lesson, quiet

__all__ = ["lesson", "quiet"]
