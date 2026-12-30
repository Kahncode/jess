"""
Which requests of the MCP client go to a server: read here, one JSON-RPC message each, before a key or a token is added.

A message is written again from what was read, so what was checked is what leaves. Only a call of a tool that was picked
goes, and one of an action only as the effect it was allowed as (`jess_secrets.effects`).
"""

import json
from dataclasses import dataclass
from typing import Any

from jess_secrets.errors import EffectNotAllowedError, RefusedAddressError, RefusedHeaderError
from shared.mcp_contract import McpRequest, McpServer, McpUse
from shared.tool_use import ToolUse, tool_action

_METHODS = frozenset({"initialize", "server/discover", "ping", "tools/list"})
_CALL = "tools/call"
_HEADERS = frozenset(
    {"accept", "content-type", "last-event-id", "mcp-method", "mcp-name", "mcp-protocol-version", "mcp-session-id"}
)
_PARAMETERS = "mcp-param-"


@dataclass(frozen=True)
class Checked:
    headers: dict[str, str]
    body: bytes
    # An action: it leaves only by your yes, or a rule of yours
    acts: bool


def checked(request: McpRequest, server: McpServer) -> Checked:
    headers = {
        name.lower(): value
        for name, value in request.headers.items()
        if name.lower() in _HEADERS or name.lower().startswith(_PARAMETERS)
    }
    if not all(value.isascii() and value.isprintable() for value in headers.values()):
        raise RefusedHeaderError
    if request.method != "POST":
        if request.body or request.effect is not None:
            raise RefusedAddressError
        return Checked(headers, b"", acts=False)
    message = _message(request.body)
    acts = _acts(message, request, server)
    return Checked(headers, json.dumps(message).encode(), acts)


def checked_use(use: McpUse, server: McpServer) -> bool:
    """The same, for a server in the sandbox, which `jess` calls itself. Whether it is an action."""
    return _acts({"method": _CALL, "params": {"name": use.name, "arguments": use.arguments}}, use, server)


def _message(body: bytes) -> dict[str, Any]:
    try:
        message = json.loads(body)
    except ValueError, RecursionError:
        raise RefusedAddressError from None
    # Not a list of several, and an answer to the server says nothing Jess holds: it offers servers nothing to ask for
    if not isinstance(message, dict) or not isinstance(message.get("method", ""), str):
        raise RefusedAddressError
    return message


def _acts(message: dict[str, Any], request: McpRequest | McpUse, server: McpServer) -> bool:
    method = message.get("method")
    if method != _CALL:
        known = method is None or method in _METHODS or method.startswith("notifications/")
        if not known or request.effect is not None:
            raise RefusedAddressError
        return False
    asked = message.get("params")
    name = asked.get("name") if isinstance(asked, dict) else None
    arguments = (asked.get("arguments") or {}) if isinstance(asked, dict) else None
    if not isinstance(name, str) or not isinstance(arguments, dict):
        raise RefusedAddressError
    if name in server.reads and name not in server.actions:
        if request.effect is not None:
            raise EffectNotAllowedError
        return False
    if name not in server.actions:
        raise RefusedAddressError
    _check_claim(request, ToolUse.of(name, arguments))
    return True


def _check_claim(request: McpRequest | McpUse, use: ToolUse) -> None:
    """That what is allowed is this call. A server's action may reach anyone, and nothing undoes it."""
    claim = request.effect
    if (
        claim is None
        or claim.tool != use
        or claim.action != tool_action(use.name)
        or not claim.reaches_others
        or claim.undoable
    ):
        raise EffectNotAllowedError
