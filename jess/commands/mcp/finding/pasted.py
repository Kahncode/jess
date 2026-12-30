"""
A configuration of another assistant in what you write (tech §5.2): found by code, and out of the text before it is kept.

Its keys may be of no known format, so the whole of it goes, whatever it holds. One that looks like a configuration and
can't be read is refused whole: the text may hold a key nobody can point at.
"""

import json
import re
from dataclasses import dataclass

from jess.commands.mcp.local.configuration import read_servers, servers_in
from jess.commands.mcp.local.taken import CannotRun, Found, FoundOnTheWeb, NotAConfigurationError, Refused

# How one begins, in JSON that can't be read or is cut
_LOOKS_LIKE = re.compile(r"""["']?(mcpServers|env|headers)["']?\s*:\s*\{""")
_WHY = {
    CannotRun.ON_THE_WEB: "its address isn't one on the web",
    CannotRun.YOUR_FILES: "it needs something of your computer",
    CannotRun.DOCKER: "it needs Docker",
    CannotRun.UNKNOWN_COMMAND: "I don't know how to start it",
    CannotRun.KEY_IN_COMMAND: "its key is where I can't keep it safe",
    CannotRun.TOO_MANY: "it has more options than I take",
}


@dataclass(frozen=True)
class Pasted:
    # The rest of what you wrote, with a few words in its place
    text: str
    servers: list[Found | FoundOnTheWeb | Refused]


def take_configurations(text: str) -> Pasted:
    """NotAConfigurationError: there is one, and it can't be read."""
    servers, kept, at = list[Found | FoundOnTheWeb | Refused](), list[str](), 0
    decoder, start = json.JSONDecoder(), text.find("{")
    while start >= 0:
        end = start + 1
        try:
            said, over = decoder.raw_decode(text, start)
        except ValueError, RecursionError:
            pass
        else:
            if servers_in(said):
                read, end = read_servers(said), over
                servers += read
                kept += [text[at:start], _in_its_place(read)]
                at = end
        start = text.find("{", end)
    kept.append(text[at:])
    if any(_LOOKS_LIKE.search(each) for each in kept):
        # Its beginning may be left of one that was read: `"mcpServers": ` alone holds nothing
        raise NotAConfigurationError
    return Pasted("".join(kept), servers)


def _in_its_place(read: list[Found | FoundOnTheWeb | Refused]) -> str:
    names = [
        f"{each.name}: can't be connected, {_WHY[each.why]}" if isinstance(each, Refused) else each.name
        for each in read
    ]
    return f"[a configuration, kept apart: {'; '.join(names)}]"
