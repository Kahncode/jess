"""
Workspaces (tech §1.7): the files a task's runs work on, sent to the sandbox and taken back.

- `folder`: the files themselves, in a folder nothing in their names or links leads out of.
- `kept`: which one a run has, what is taken back from a program, and whose words that makes them.
- `room`: how much they may take, and `hosts`: which services code may reach. You say both, on a card
  (`jess.commands.proposals.workspaces`).
- `packages`: those installed for the script library. `way_out`: a run's opening to the network, while a program needs it.
- `tidying`: the nightly script that removes those of closed tasks, and the idle ones.
"""

from jess.commands.workspaces import folder, hosts, kept, room, tidying

__all__ = ["folder", "hosts", "kept", "room", "tidying"]
