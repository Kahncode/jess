"""
MCP servers on the web, connected by their address, with no code for any one of them (tech §5.2).

- `views`, `commands`, `tools`: a server, its tools as you accepted them, and what you choose.
- `pins`: a tool as its server describes it, and what changed since you accepted it.
- `client`: speaks MCP. Each request goes through `secrets`, which holds the key or the sign-in.
- `managing`: connecting: a look, signing in, listing, picking, trying and removing.
- `incidents`: the cards when one ends, or changed its tools.
- `using`: a read's answer. `acting`: an action, which goes through the trust rules like any other effect.
"""

from jess.commands.mcp import acting, commands, incidents, managing, tools

__all__ = ["acting", "commands", "incidents", "managing", "tools"]
