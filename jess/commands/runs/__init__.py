"""
The time engine's runs (tech §3.1): routines registered in code, the runs of their scripts, and starting them.

- `registry`: register a routine: its name, its script and how its next time is computed.
- `routines`: a routine goes on once a test-fire of it worked.
- `starting`: claim the due wakes, test-fire a routine, and find the runs cut short.
- `running`: a run's job, which records its result and output and moves its wake on.
- `late`: late limits, for wakes that came due while Jess was offline.
- `missed`: the one card for what was missed, past its late limit.
- `holds`: what holds a routine's times: a pause, its space's, a skip, a move.
- `pausing`: pause, resume, skip or move the next time of a routine, and the space it works for.
- `leases`: the lease of a model's or an agent's run, and its end. `agents`: the jobs of agent runs. `events`: what a run
  did, in order.
- `stopping`: Stop, for one run. `parking`: a run that asked you ends, and your answer starts another; `questions`: its
  cards.
- `read`: the runs of the routines, as Automations shows them.
"""

from jess.commands.runs import (
    agents,
    alerts,
    cards,
    events,
    holds,
    late,
    leases,
    missed,
    parking,
    pausing,
    policy,
    questions,
    read,
    registry,
    routines,
    running,
    starting,
    stopping,
)

__all__ = [
    "agents",
    "alerts",
    "cards",
    "events",
    "holds",
    "late",
    "leases",
    "missed",
    "parking",
    "pausing",
    "policy",
    "questions",
    "read",
    "registry",
    "routines",
    "running",
    "starting",
    "stopping",
]
