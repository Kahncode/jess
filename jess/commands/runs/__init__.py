"""
The time engine's runs (tech §3.1): routines registered in code, the runs of their scripts, and starting them.

- `registry`: register a routine: its name, its script and how its next time is computed.
- `routines`: a routine goes on once a test-fire of it worked.
- `starting`: claim the due wakes, test-fire a routine, and find the runs cut short.
- `running`: a run's job, which records its result and output and moves its wake on.
- `read`: the routines and their last runs.
"""

from jess.commands.runs import alerts, cards, policy, read, registry, routines, running, starting

__all__ = ["alerts", "cards", "policy", "read", "registry", "routines", "running", "starting"]
