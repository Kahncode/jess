"""
An account as a whole (tech §5.1): its connection, its secrets, its calendars and the Jess calendar together.

- `catching_up`: after signing in again, the Jess calendar found and what changed meanwhile read.
- `removing`: the account leaves Jess, in one step.
- `new_home`: where the Jess calendar goes when the account that held it is gone.
"""

from jess.commands.accounts import catching_up, new_home, removing

__all__ = ["catching_up", "new_home", "removing"]
