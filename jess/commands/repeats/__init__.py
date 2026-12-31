"""
What you ask for again (features §2, tech §4.6, D170): the second time, Jess offers to keep how it does it.

- `noting`: after a reply, what you asked and the steps it took, compared with before by code alone. Most replies cost
  nothing here.
- `same_task`: when it looks the same, one typed answer of a model says whether it is, and in which form to keep it.
- `offer`: the question under the reply, asked once for each task. No keeps it as it is, for good.

As built: docs/as-built/learning.md.
"""

from jess.commands.repeats import offer, same_task

__all__ = ["offer", "same_task"]
