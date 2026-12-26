"""
Effects (tech §1.5, features §9): what Jess does outside its own database, and whether it acts, asks or refuses.

- `actions`: what an effect declares of itself, in typed fields code derives from the real action.
- `deciding`: the one place that decides. `requesting`: the command that applies it for a run: it begins, or asks.
- `confidentiality`: whether its text may carry another matter's details. `checker`: whether what nobody will see first
  is what you asked for. Both can only ask you. `your_words`: what you wrote for it, which both read.
- `approving`: the card, and what its yes and its no write. `trust`: your rules, and the list of what Jess can do.
- `journal`: each effect written down before it is made, and how it ended. `doing`: making it, once.
- `uncertain`: one that was cut short, which only you can settle.

How to add one: docs/guides/agent-runs.md, Effects.
"""

from jess.commands.effects import (
    approving,
    checker,
    confidentiality,
    deciding,
    doing,
    journal,
    requesting,
    trust,
    uncertain,
)

__all__ = [
    "approving",
    "checker",
    "confidentiality",
    "deciding",
    "doing",
    "journal",
    "requesting",
    "trust",
    "uncertain",
]
