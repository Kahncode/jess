"""
What Jess found of an API, as you are asked about it (tech §5.8): its hosts, its key and its operations, all in one yes.

From an OpenAPI file or a draft alike, an operation becomes a tool here. It is a read only when it is plainly one: a GET
that nothing in its name says does something. The description's own word for it is never taken.
"""

import hashlib
import json
import re
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from jess.commands.layer import CommandError
from jess.commands.mcp.pins import TITLE_LENGTH, ListedTool, Pin, one_line
from jess.db.plain import plain
from shared.api_contract import MOST_API_HOSTS, MOST_ROUTES, Api, ApiKey, ApiOperation, ApiRequest
from shared.mcp_contract import MAX_TOOLS

# Of one operation's description and arguments, in characters: an API has many
LONGEST_OPERATION = 8_000
_NAME_LENGTH, _DESCRIPTION = 100, 1_500
_ACTS = frozenset(
    [
        "add",
        "approve",
        "archive",
        "cancel",
        "clear",
        "close",
        "confirm",
        "create",
        "deactivate",
        "delete",
        "destroy",
        "disable",
        "edit",
        "enable",
        "erase",
        "execute",
        "insert",
        "invite",
        "kick",
        "kill",
        "logout",
        "mark",
        "merge",
        "modify",
        "move",
        "patch",
        "pay",
        "publish",
        "purge",
        "put",
        "refund",
        "regenerate",
        "reject",
        "remove",
        "rename",
        "reset",
        "restart",
        "restore",
        "revoke",
        "rotate",
        "save",
        "send",
        "set",
        "shutdown",
        "start",
        "stop",
        "submit",
        "subscribe",
        "terminate",
        "trigger",
        "unsubscribe",
        "update",
        "upload",
        "write",
    ]
)
_WORDS = re.compile(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])")


class NotAnApiError(CommandError):
    """In words for you."""

    status = 422
    code = "not_an_api"

    def __init__(self, why: str) -> None:
        super().__init__(why)


class Proposal(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")
    hosts: list[str]
    # None: it says it needs none
    key: ApiKey | None
    tools: list[ListedTool]
    # Every operation there is (`ApiRequest.route`), those left out too
    routes: list[Annotated[str, StringConstraints(max_length=4096)]] = Field(max_length=MOST_ROUTES)
    # Those Jess can't use: at another kind of address, too long, or with a form it doesn't send
    left_out: int = 0
    # A model wrote it from the documentation, and code checked it against the pages. None: it is the API's own file
    pages: list[str] | None = None
    # Of its hosts' domains: those registered in the last 30 days, and those nobody could tell of
    new_domains: list[str] = []
    unchecked_domains: list[str] = []

    def digest(self) -> str:
        """What your yes names: exactly these hosts, this key's place and these operations."""
        # Sorted: PostgreSQL keeps the keys of JSON in an order of its own
        said = json.dumps(self.model_dump(mode="json"), sort_keys=True)
        return hashlib.sha256(said.encode()).hexdigest()


class Described(BaseModel):
    """One operation, whoever described it."""

    model_config = ConfigDict(frozen=True)
    name: str
    title: str
    description: str
    input: dict[str, Any]
    request: ApiRequest


def as_tool(found: Described) -> ListedTool:
    """ValueError: it is too long."""
    acts = not is_plainly_a_read(found)
    about = plain(found.description.strip())[:_DESCRIPTION]
    pin = Pin(
        title=one_line(found.title or found.name)[:TITLE_LENGTH] or "No title",
        description=f"{about}\n\n{found.request.route}".strip(),
        input=plain(found.input),
        acts=acts,
        # Nothing in a description says that an action only adds
        deletes=acts,
        request=found.request,
    )
    if len(pin.model_dump_json()) > LONGEST_OPERATION:
        msg = "too long"
        raise ValueError(msg)
    return ListedTool(name=found.name, pin=pin)


def is_plainly_a_read(found: Described) -> bool:
    """By its method, its name, the first word of its title and the words its path is made of."""
    if found.request.method != "GET":
        return False
    said = [*_words(found.name), *_words(found.title)[:1], *_words(re.sub(r"\{[^}]*\}", "", found.request.path))]
    return _ACTS.isdisjoint(said)


def _words(text: str) -> list[str]:
    return [each.lower() for each in _WORDS.findall(text)]


def named(operation: str | None, method: str, path: str, taken: set[str]) -> str:
    """Its own name, or one of its method and path. Each once."""
    raw = operation or f"{method.lower()} {path}"
    name = re.sub(r"[^A-Za-z0-9_.-]+", "_", raw).strip("_.")[:_NAME_LENGTH] or method.lower()
    found, number = name, 2
    while found in taken:
        found, number = f"{name}_{number}", number + 1
    taken.add(found)
    return found


def proposed(
    tools: list[ListedTool], routes: list[str], key: ApiKey | None, *, left_out: int, pages: list[str] | None = None
) -> Proposal:
    """NotAnApiError: nothing of it can be used."""
    kept = tools[:MAX_TOOLS]
    hosts = sorted({each.pin.request.host for each in kept if each.pin.request})
    if not kept:
        why = "I found no operation in it that I can use: they must be on the web, at HTTPS addresses"
        raise NotAnApiError(why)
    if len(hosts) > MOST_API_HOSTS or len(routes) > MOST_ROUTES:
        why = "It is too large for me: it has more hosts or operations than I take"
        raise NotAnApiError(why)
    found = Proposal(
        hosts=hosts,
        key=key,
        tools=sorted(kept, key=lambda each: each.name),
        routes=sorted(set(routes)),
        left_out=left_out + len(tools) - len(kept),
        pages=pages,
    )
    check_with(found, key)
    return found


def check_with(found: Proposal, key: ApiKey | None) -> None:
    """As `secrets` will hold it. NotAnApiError: it wouldn't take it, as when a parameter is where the key goes."""
    try:
        operations = [
            ApiOperation(name=each.name, request=each.pin.request) for each in found.tools if each.pin.request
        ]
        Api(hosts=tuple(found.hosts), key=key, operations=tuple(operations), routes=tuple(found.routes))
    except ValidationError:
        why = "What it says of its key and of its operations doesn't fit together, so I can't keep its key apart"
        raise NotAnApiError(why) from None
