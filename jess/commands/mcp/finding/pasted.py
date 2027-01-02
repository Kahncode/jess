"""
A configuration of another assistant in what you write (tech §5.2): found by code, and out of the text before it is kept.

Its keys may be of no known format, so the whole of it goes, whatever it holds. One that looks like a configuration and
can't be read is refused whole: the text may hold a key nobody can point at. JSON and code that only have an address or a
command in them are yours, and stay.
"""

import json
import re
from dataclasses import dataclass
from typing import Any

from jess.commands.mcp.local.configuration import read_servers, servers_in
from jess.commands.mcp.local.keys import key_in_command
from jess.commands.mcp.local.taken import CannotRun, Found, FoundOnTheWeb, NotAConfigurationError, Refused

# How one begins, whatever is in it
_NAMED = re.compile(r"""["']?mcpServers["']?\s*:\s*\{""")
# What a server alone has, in JSON that can't be read or is cut: both of a pair
_CUT = [
    (re.compile(r"""["']command["']\s*:\s*["']"""), re.compile(r"""["'](env|args)["']\s*:\s*[\[{]""")),
    (
        re.compile(
            r"""["'](url["']\s*:\s*["']https?:|type["']\s*:\s*["'](http|sse|streamable-?http)["'])""", re.IGNORECASE
        ),
        re.compile(r"""["']headers["']\s*:\s*\{"""),
    ),
]
# How a server on the web is reached, in the words of the configurations
_ON_THE_WEB = {"http", "sse", "streamable-http", "streamablehttp"}
# What starts a package, alone or with the word after it
_LAUNCHERS = {"uvx", "npx", "bunx", "docker", "podman"}
_LAUNCHERS_WITH = {("uv", "tool"), ("pipx", "run"), ("npm", "exec"), ("pnpm", "dlx"), ("yarn", "dlx")}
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
    # What stays, each object of it that can be read and is no configuration left empty
    unread, seen = list[str](), 0
    decoder, start = json.JSONDecoder(), text.find("{")
    while start >= 0:
        end = start + 1
        try:
            said, over = decoder.raw_decode(text, start)
        except ValueError, RecursionError:
            pass
        else:
            if _is_one(said):
                read, end = read_servers(said), over
                servers += read
                kept += [text[at:start], _in_its_place(read)]
                unread.append(text[seen:start])
                at = seen = end
            elif not _has_one_inside(said):
                end = over
                unread += [text[seen:start], "{}"]
                seen = end
        start = text.find("{", end)
    kept.append(text[at:])
    unread.append(text[seen:])
    # Its beginning may be left of one that was read: `"mcpServers": ` alone holds nothing
    if any(_NAMED.search(each) for each in kept) or _is_cut("".join(unread)):
        raise NotAConfigurationError
    return Pasted("".join(kept), servers)


def _is_one(said: object) -> bool:
    """Only what is clearly one: other JSON has addresses and commands too."""
    if not isinstance(said, dict) or not (servers := servers_in(said)):
        return False
    if any(isinstance(part, dict) and part.get("mcpServers") for part in (said, said.get("mcp"))):
        return True
    return any(_is_server(each) for each in servers.values())


def _is_server(said: dict[str, Any]) -> bool:
    command, arguments = said.get("command"), said.get("args")
    if isinstance(command, str):
        words = [command, *(str(each) for each in arguments)] if isinstance(arguments, list) else [command]
        return isinstance(said.get("env"), dict) or _starts_a_package(words) or key_in_command(tuple(words[1:]))
    if not isinstance(said.get("url"), str) or "method" in said:
        # With a method, it is a request
        return False
    return isinstance(said.get("headers"), dict) or str(said.get("type")).lower() in _ON_THE_WEB


def _starts_a_package(words: list[str]) -> bool:
    command = re.split(r"[/\\]", words[0])[-1].lower().removesuffix(".exe").removesuffix(".cmd")
    if command == "cmd" and [each.lower() for each in words[1:2]] == ["/c"] and len(words) > 2:  # noqa: PLR2004
        return _starts_a_package(words[2:])
    return len(words) > 1 and (command in _LAUNCHERS or (command, words[1]) in _LAUNCHERS_WITH)


def _has_one_inside(said: object) -> bool:
    left = [said]
    while left:
        each = left.pop()
        if _is_one(each):
            return True
        left += each.values() if isinstance(each, dict) else each if isinstance(each, list) else []
    return False


def _is_cut(text: str) -> bool:
    return any(one.search(text) and other.search(text) for one, other in _CUT)


def _in_its_place(read: list[Found | FoundOnTheWeb | Refused]) -> str:
    names = [
        f"{each.name}: can't be connected, {_WHY[each.why]}" if isinstance(each, Refused) else each.name
        for each in read
    ]
    return f"[a configuration, kept apart: {'; '.join(names)}]"
