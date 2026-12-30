"""
Connecting an MCP server (tech §5.2), as `jess` and the `secrets` container say it to each other.

`jess` speaks MCP and knows the tools; `secrets` is the only way to the server. It keeps where the connection goes and
which of its tools were picked (`McpServer`), signs in, and adds the key or the token to each request (`McpRequest`),
which it reads first: a call of any other tool, or of an action nothing allowed, isn't sent.

One that runs in the sandbox is reached by `jess` itself. `secrets` keeps the hosts you accepted for it, holds its keys to
them, and says of each use whether it may be made (`McpUse`).

An API connected from its description (tech §5.8) is a connection like these, whose tools are its operations: `jess` names
one, with its arguments, and `secrets` writes the request (`shared.api_contract`).
"""

from enum import StrEnum
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from pydantic import Base64Bytes, Field, StringConstraints, model_validator

from shared.api_contract import Api
from shared.effect_contract import Claim
from shared.forward_contract import RunLease
from shared.secrets_contract import Connection, Data, Expiry, Host, Line
from shared.sign_in_contract import AccountRef
from shared.tool_use import ToolName

# Where a service sends the browser back, under Jess's address. It is typed at a service for an app made there
MCP_REDIRECT_PATH = "/oauth/callback"
MCP_STREAM_PATH = "/mcp/stream"
MCP_USE_PATH = "/mcp/uses"
MCP_REFUSED = "mcp_refused"
MCP_PREFIX = "mcp:"
MAX_TOOLS = 500
LONGEST_ADDRESS = 2048

Address = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=LONGEST_ADDRESS)]
HeaderName = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9-]{1,64}$")]
HeaderPrefix = Annotated[str, StringConstraints(pattern=r"^[A-Za-z ]{0,32}$")]
# A variable of a local server's environment
Variable = Annotated[str, StringConstraints(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")]
MOST_HOSTS, MOST_KEYS = 20, 5
_Tools = Annotated[tuple[ToolName, ...], Field(max_length=MAX_TOOLS)]


def mcp_connection(connection_id: UUID) -> str:
    """How the vault names a server's connection."""
    return f"{MCP_PREFIX}{connection_id}"


def is_mcp(connection: str) -> bool:
    return connection.startswith(MCP_PREFIX)


class Way(StrEnum):
    """How Jess signs in to a server, in the order they are offered. Stored: never rename one."""

    # It lets anyone in
    OPEN = "open"
    # Jess registers itself there, and you sign in
    REGISTRATION = "registration"
    KEY = "key"
    # You make an app at the service, and sign in with it
    APP = "app"
    # It runs in the sandbox: its keys are in its environment, as placeholders
    LOCAL = "local"


# Those of a server on the web
WebWay = Literal[Way.OPEN, Way.REGISTRATION, Way.KEY, Way.APP]


class McpRefusal(StrEnum):
    """Why a server can't be connected, or a request to it wasn't answered. The `refusal` `secrets` answers."""

    # What answers there isn't an MCP server
    NOT_A_SERVER = "not_a_server"
    # It asks for a sign-in and doesn't say where, in a form Jess trusts
    NO_SIGN_IN = "no_sign_in"
    REGISTRATION_REFUSED = "registration_refused"
    CLIENT_REFUSED = "client_refused"
    STATE_REFUSED = "state_refused"
    CANCELLED = "sign_in_cancelled"
    SIGN_IN_REFUSED = "sign_in_refused"
    ENDED = "sign_in_ended"
    KEY_REFUSED = "key_refused"
    # `secrets` doesn't know Jess's address, so there is nowhere to come back to
    NO_ADDRESS = "no_address"
    # Nothing to sign in with yet
    NOT_SIGNED_IN = "not_signed_in"


class LocalKey(Data):
    """A key of a local server, as the inventory describes it: kept as it is when its hosts change."""

    secret_id: UUID
    variable: Variable
    purpose: Line
    expires_at: Expiry | None = None


class McpServer(Data):
    """A connection as `secrets` keeps it: where it goes, how it signs in, and the tools that were picked."""

    user: UUID
    connection: Connection
    # Never another one: a new address is a new connection. None: it runs in the sandbox, or `api` says where it goes
    address: Address | None = None
    way: Way
    # Where its key goes: `<header>: <prefix><key>`
    key_header: HeaderName = "Authorization"
    key_prefix: HeaderPrefix = "Bearer "
    reads: _Tools = ()
    actions: _Tools = ()
    # Of one in the sandbox: all it reaches, and the keys that go there alone
    hosts: Annotated[tuple[Host, ...], Field(max_length=MOST_HOSTS)] = ()
    keys: Annotated[tuple[LocalKey, ...], Field(max_length=MOST_KEYS)] = ()
    # Of an API connected from its description
    api: Api | None = None

    @model_validator(mode="after")
    def _is_one_or_the_other(self) -> Self:
        local = self.way is Way.LOCAL
        if self.api is not None:
            return self._is_an_api(self.api)
        if local != (self.address is None) or (not local and (self.hosts or self.keys)):
            msg = "a server has an address, or runs in the sandbox with its hosts and its keys"
            raise ValueError(msg)
        return self

    def _is_an_api(self, api: Api) -> Self:
        """Whatever else says that an operation reads, only one that gets something does."""
        methods = {each.name: each.request.method for each in api.operations}
        way = Way.OPEN if api.key is None else Way.KEY
        if self.address is not None or self.hosts or self.keys or self.way is not way:
            msg = "an API has its hosts, and its key or none"
            raise ValueError(msg)
        if {*self.reads, *self.actions} != methods.keys() or any(methods[each] != "GET" for each in self.reads):
            msg = "each tool is an operation, and a read is a GET"
            raise ValueError(msg)
        return self


class LookAt(Data):
    address: Address


class McpLook(Data):
    """What a server asks for: nothing (`open`), or a sign-in, in the ways it leaves."""

    ways: tuple[Way, ...]


class OpenApp(Data):
    """A secure field for the client ID and secret of the app you made at the service, in JSON (`AppTyped`)."""

    account: AccountRef


class AppTyped(Data):
    client_id: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[\x21-\x7e]{1,500}$")]
    # None: the service gave none
    client_secret: Annotated[
        str | None, StringConstraints(strip_whitespace=True, pattern=r"^[\x21-\x7e]{1,2000}$"), Field(repr=False)
    ] = None


class StartMcpSignIn(Data):
    account: AccountRef


class StartedMcpSignIn(Data):
    """The service's address to open: good once, within `seconds`."""

    address: str
    seconds: int


_Brought = Annotated[str, Field(max_length=8192)]


class FinishMcpSignIn(Data):
    """What the redirect brought, as it came: `secrets` checks it."""

    state: _Brought
    code: Annotated[_Brought | None, Field(repr=False)] = None
    error: _Brought | None = None
    # Who says it answers (RFC 9207)
    iss: _Brought | None = None


class SignedInServer(Data):
    user: UUID
    connection: Connection


class McpRequest(Data):
    """One HTTP request of the MCP client. `body` is one JSON-RPC message, which `secrets` reads."""

    user: UUID
    connection: Connection
    run: RunLease | None = None
    # The effect a call of an action makes; None for all the rest
    effect: Claim | None = None
    method: Literal["GET", "POST", "DELETE"]
    url: Annotated[str, StringConstraints(max_length=8192)]
    headers: dict[str, str] = Field(default_factory=dict)
    body: Base64Bytes = b""


class McpUse(Data):
    """
    One use of a tool, by its name and arguments.

    Of a server in the sandbox, `jess` makes it itself once `secrets` said that it may. Of an API, `secrets` makes it.
    """

    user: UUID
    connection: Connection
    name: ToolName
    arguments: dict[str, Any]
    run: RunLease | None = None
    # The effect a call of an action makes; None for a read
    effect: Claim | None = None
