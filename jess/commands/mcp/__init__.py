"""
MCP servers, on the web or in the sandbox, with no code for any one of them (tech §5.2).

- `views`, `commands`, `tools`: a server, its tools as you accepted them, and what you choose.
- `pins`: a tool as its server describes it, and what changed since you accepted it.
- `client`: speaks MCP. Each request goes through `secrets`, which holds the key or the sign-in.
- `managing`: connecting: a look, signing in, listing, picking, trying and removing.
- `incidents`: the cards when one ends, or changed its tools.
- `using`: a read's answer. `acting`: an action, which goes through the trust rules like any other effect.
- `telling`: what `secrets` keeps of a server.
- `apis`: an API with no MCP server, connected from its description.
- `finding`: what Jess found when you asked to connect something, before it is one of these.
- `searching`: the tools that search the web in Jess's place.
- `local`: one made for your own computer, which runs in the sandbox instead.
"""

from jess.commands.mcp import acting, commands, incidents, managing, searching, tools
from jess.commands.mcp.apis import commands as api_commands
from jess.commands.mcp.finding import rows as found_rows
from jess.commands.mcp.local import commands as local_commands
from jess.commands.mcp.local import reached

__all__ = [
    "acting",
    "api_commands",
    "commands",
    "found_rows",
    "incidents",
    "local_commands",
    "managing",
    "reached",
    "searching",
    "tools",
]
