"""
Updates that ask first (tech §1.10): the versions the host updater offers, their card, and what each update did.

- `offers`: the offer, its card and its answer, which the updater reads through the admin API.
- `results`: each result the updater reports, once: a line in Activity and a row of the history.
- `self_check`: the card of the security self-check's failures, which the updater reports at each run.
- `read`: the Updates page.
"""

from jess.commands.updates import offers, read, results, self_check

__all__ = ["offers", "read", "results", "self_check"]
