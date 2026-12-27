"""
Effects (tech §1.5, features §9): what Jess does outside its own database, and whether it acts, asks or refuses.

- `actions`: what an effect declares of itself, in typed fields code derives from the real action.
- `deciding`: the one place that decides. `requesting`: the command that applies it for a run: it begins, or asks.
- `confidentiality`: whether its text may carry another matter's details, and `page_sources`, another person's or
  company's from the brain, or `file_sources`, a file's. `core_sharing`: whether it gives away your core facts. `checker`: whether what nobody will see
  first is what you asked for. `recipients`: whether each address fits who you meant. All can only ask you. `checking`:
  what they say together. `your_words`: what you wrote for it. `judging`: how a model is asked.
- `cards`: the card, and `approving`: what its yes and its no write. `trust`: your rules, and the list of what Jess can do.
- `journal`: each effect written down before it is made, and how it ended. `doing`: making it, once.
- `looking`: one cut short is first looked for at its service. `uncertain`: one that can't be found, which only you can
  settle.
- `threads`: whose the emails a run read are. `reshowing`: the open card of an effect whose target you changed.

How to add one: docs/guides/agent-runs.md, Effects.
"""

from jess.commands.effects import (
    approving,
    cards,
    checker,
    confidentiality,
    core_sharing,
    deciding,
    doing,
    file_sources,
    journal,
    looking,
    page_sources,
    requesting,
    reshowing,
    threads,
    trust,
    uncertain,
)

__all__ = [
    "approving",
    "cards",
    "checker",
    "confidentiality",
    "core_sharing",
    "deciding",
    "doing",
    "file_sources",
    "journal",
    "looking",
    "page_sources",
    "requesting",
    "reshowing",
    "threads",
    "trust",
    "uncertain",
]
