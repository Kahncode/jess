"""
A tool as its server describes it (tech §5.2), kept as you accepted it: any change of it waits for your yes.

The name is the tool's own, never pinned: another name is another tool.
"""

import hashlib
import json
from collections.abc import Iterable
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from jess.db.plain import plain
from shared.api_contract import ApiRequest
from shared.core.logging import get_logger
from shared.mcp_contract import MAX_TOOLS

# What one tool may add to a prompt, in characters: a longer one isn't listed
LONGEST = 20_000
_NAME_LENGTH, TITLE_LENGTH = 200, 80
type Part = Literal["title", "description", "input", "acts", "deletes", "request"]


class Pin(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    title: str
    description: str
    # The JSON Schema of its arguments
    input: dict[str, Any]
    # It does something. All that the server doesn't mark as read-only
    acts: bool
    # It may delete or change what is there. All that acts, unless the server says that it only adds
    deletes: bool
    # Of an API's operation: what is sent, and where. None: a server's tool
    request: ApiRequest | None = None

    def stored(self) -> dict[str, Any]:
        return self.model_dump(mode="json", exclude={"request"} if self.request is None else None)

    def digest(self) -> str:
        return hashlib.sha256(json.dumps(self.stored(), sort_keys=True).encode()).hexdigest()


class ListedTool(BaseModel):
    """A tool in a server's list."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    name: str
    pin: Pin


class Difference(BaseModel):
    """One part of a tool that isn't as you accepted it. `before`: None for a new tool."""

    part: Part
    before: str | None
    after: str


def listed_tools(tools: Iterable[Any]) -> tuple[ListedTool, ...]:
    """What the server's list says, each name once, in the order of their names."""
    found: dict[str, ListedTool] = {}
    for tool in tools:
        name, hints = str(tool.name), tool.annotations
        acts = hints is None or hints.read_only_hint is not True
        pin = Pin(
            title=one_line(tool.title or (hints and hints.title) or name)[:TITLE_LENGTH] or "No title",
            description=plain((tool.description or "").strip()),
            input=plain(tool.input_schema),
            acts=acts,
            deletes=acts and (hints is None or hints.destructive_hint is not False),
        )
        usable = 0 < len(name) <= _NAME_LENGTH and name.isprintable() and name not in found
        if not usable or len(pin.model_dump_json()) > LONGEST or len(found) >= MAX_TOOLS:
            get_logger().warning("Left out a tool of a server: its name or its length", length=len(name))
            continue
        found[name] = ListedTool(name=name, pin=pin)
    return tuple(found[name] for name in sorted(found))


def differences(accepted: Pin | None, offered: Pin) -> list[Difference]:
    before, after = _parts(accepted) if accepted else {}, _parts(offered)
    return [
        Difference(part=part, before=before.get(part), after=text)
        for part, text in after.items()
        if before.get(part) != text
    ]


def _parts(pin: Pin) -> dict[Part, str]:
    parts: dict[Part, str] = {
        "title": pin.title,
        "description": pin.description,
        "input": json.dumps(pin.input, indent=2, sort_keys=True, ensure_ascii=False),
        "acts": "yes" if pin.acts else "no",
        "deletes": "yes" if pin.deletes else "no",
    }
    if pin.request is not None:
        parts["request"] = pin.request.route
    return parts


def one_line(text: str) -> str:
    return " ".join("".join(each if each.isprintable() else " " for each in plain(text)).split())
