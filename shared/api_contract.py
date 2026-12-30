"""
An API you connected from its description (tech §5.8), as `jess` and the `secrets` container say it to each other.

`jess` only names an operation and gives its arguments (`shared.mcp_contract.McpUse`). `secrets` keeps the operations you
picked, writes the request itself from what it kept (`shared.api_requests`), and adds the key.
"""

import re
from enum import StrEnum
from typing import Annotated, Literal, Self

from pydantic import Field, StringConstraints, model_validator

from shared.addresses import https_address
from shared.domains import is_public
from shared.secrets_contract import Data, Host
from shared.tool_use import ToolName

API_USE_PATH = "/mcp/apis/uses"
MOST_ROUTES, MOST_API_HOSTS = 5_000, 20
# The argument that holds a request's body, whatever the API calls it
BODY = "body"

# Other names for the method or the address: a service that reads one does something else than what was picked
_OTHERWISE = re.compile(
    r"x-http-method.*|x-method.*|x-original-.*|x-rewrite-.*|x-forwarded.*|forwarded|host|authorization|cookie"
    r"|content-.*|transfer-encoding|connection|upgrade|expect|te|trailer|keep-alive|proxy-.*|sec-.*",
    re.IGNORECASE,
)
_HEADER = re.compile(r"[A-Za-z0-9-]{1,64}")
_HOLE = re.compile(r"\{([^{}/]+)\}")
# What a path holds beside its holes: as it is sent, and nothing that ends it or climbs
_PLAIN_PATH = re.compile(r"/[A-Za-z0-9/_.~:@!$&'()*+,=-]*")

_Name = Annotated[str, StringConstraints(min_length=1, max_length=200, pattern=r"^[^\x00-\x1f\x7f]+$")]
type Method = Literal["GET", "POST", "PUT", "PATCH", "DELETE"]


class Place(StrEnum):
    PATH = "path"
    QUERY = "query"
    HEADER = "header"


class Style(StrEnum):
    """How a list or an object is written in a query."""

    REPEATED = "repeated"
    COMMAS = "commas"
    # A pair for each key: `name[key]=value`
    DEEP = "deep"
    JSON = "json"


class Parameter(Data):
    # As a run gives it: two of one name in two places are told apart
    argument: _Name
    name: _Name
    at: Place
    style: Style = Style.REPEATED
    required: bool = False


class ApiRequest(Data):
    """What one operation sends, and where: part of what you accepted."""

    method: Method
    # HTTPS on the web, with no query
    base: Annotated[str, StringConstraints(max_length=2048)]
    # With a hole for each parameter in it: /notes/{id}
    path: Annotated[str, StringConstraints(max_length=1024)]
    parameters: Annotated[tuple[Parameter, ...], Field(max_length=100)] = ()
    body: Literal["json", "form"] | None = None

    @model_validator(mode="after")
    def _goes_where_it_says(self) -> Self:
        if (wrong := self._wrong()) is not None:
            raise ValueError(wrong)
        return self

    def _wrong(self) -> str | None:
        url, host = https_address(self.base)
        if not is_public(host) or not {"?", "#", "{"}.isdisjoint(self.base):
            return "an API is on the web, at an address without a query"
        whole = _HOLE.sub("", f"{url.path.rstrip('/')}{self.path}")
        if (
            not self.path.startswith("/")
            or not _PLAIN_PATH.fullmatch(whole)
            or any(each in {".", ".."} for each in f"{url.path}{self.path}".split("/"))
        ):
            return "a path is plain"
        holes = _HOLE.findall(self.path)
        if sorted(holes) != sorted(each.name for each in self.parameters if each.at is Place.PATH):
            return "each hole of the path has its parameter"
        named = [(each.at, each.name.lower()) for each in self.parameters]
        arguments = [each.argument for each in self.parameters]
        if len(set(named)) < len(named) or len({*arguments, BODY}) <= len(arguments):
            return "each parameter has a name of its own"
        return next((f"{each.name} may lead elsewhere" for each in self.parameters if leads_elsewhere(each)), None)

    @property
    def host(self) -> str:
        return https_address(self.base)[1]

    @property
    def route(self) -> str:
        """The method and the whole address, with its holes."""
        return f"{self.method} {self.base.rstrip('/')}{self.path}"


class ApiOperation(Data):
    name: ToolName
    request: ApiRequest


class ApiKey(Data):
    """Where an API takes its key."""

    # `basic`: the key is `name:password`, sent as HTTP's basic sign-in
    at: Literal["header", "query", "basic"] = "header"
    # Of the header, or of the parameter
    name: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.-]{1,64}$")] = "Authorization"
    # Before the key, in a header
    prefix: Annotated[str, StringConstraints(pattern=r"^[A-Za-z ]{0,32}$")] = "Bearer "

    @model_validator(mode="after")
    def _is_a_key_s_place(self) -> Self:
        if self.at == "header" and self.name.lower() != "authorization" and _OTHERWISE.fullmatch(self.name):
            msg = f"no key goes in {self.name}"
            raise ValueError(msg)
        return self


class Api(Data):
    """Where a connected API goes, and what may be asked there."""

    # Those you accepted: the key goes to no other
    hosts: Annotated[tuple[Host, ...], Field(min_length=1, max_length=MOST_API_HOSTS)]
    # None: it lets anyone in
    key: ApiKey | None = None
    # Those you picked
    operations: Annotated[tuple[ApiOperation, ...], Field(max_length=500)] = ()
    # Every one its description has, picked or not (`ApiRequest.route`): an argument may make none of these of another
    routes: Annotated[
        tuple[Annotated[str, StringConstraints(max_length=4096)], ...], Field(max_length=MOST_ROUTES)
    ] = ()

    @model_validator(mode="after")
    def _only_at_its_hosts(self) -> Self:
        if not all(is_public(host) for host in self.hosts):
            msg = "an API is on the web"
            raise ValueError(msg)
        for each in self.operations:
            if each.request.host not in self.hosts:
                msg = "an operation is at another host"
                raise ValueError(msg)
            if self.key is not None and any(_is_key(self.key, one) for one in each.request.parameters):
                msg = "the key's place is its own"
                raise ValueError(msg)
        return self


def leads_elsewhere(parameter: Parameter) -> bool:
    if parameter.at is Place.HEADER and not _HEADER.fullmatch(parameter.name):
        return True
    return parameter.at is not Place.PATH and (
        is_method(parameter.name) or _OTHERWISE.fullmatch(parameter.name) is not None
    )


def is_method(name: str) -> bool:
    """`_method`, or what a service may read as it: PHP makes an underscore of a dot or a space."""
    return name.lower() != "method" and re.sub(r"[^a-z]", "", name.lower()) == "method"


def _is_key(key: ApiKey, parameter: Parameter) -> bool:
    if key.at == "query":
        return parameter.at is Place.QUERY and parameter.name.lower() == key.name.lower()
    return parameter.at is Place.HEADER and parameter.name.lower() == key.name.lower()


def holes(path: str) -> list[str]:
    return _HOLE.findall(path)
