"""
An OpenAPI file, 3.0 or later, in JSON or YAML, as what Jess proposes (tech §5.8). Read by code, never by a model.

Anyone may have written it: whatever isn't as the standard says is left out, and nothing in it is run or fetched.
"""

import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from typing import Any, get_args
from urllib.parse import urljoin

import yaml
from pydantic import ValidationError

from jess.commands.mcp.apis.proposal import Described, NotAnApiError, Proposal, as_tool, named, proposed
from jess.commands.mcp.apis.schemas import resolved, written_out
from shared.api_contract import (
    BODY,
    ApiKey,
    ApiRequest,
    Method,
    Parameter,
    Place,
    Style,
    leads_elsewhere,
)

# In characters
LONGEST_FILE = 8_000_000
_METHODS = {each.lower(): each for each in get_args(Method.__value__)}
_FORMS = {"application/x-www-form-urlencoded": "form"}
# As the standard says: these are the request's own, whatever a file lists
_NOT_PARAMETERS = {"accept", "content-type", "authorization"}


class _Unusable(Exception):  # noqa: N818 - only this operation
    """Jess can't make this one."""


def read_openapi(text: str, address: str | None) -> Proposal | None:
    """
    None: it is something else, such as a page. NotAnApiError: it is one Jess can't use, and why.

    `address`: where it was read, which its own addresses may be relative to.
    """
    if len(text) > LONGEST_FILE or not isinstance(document := _loaded(text), dict):
        return None
    if "swagger" in document:
        why = "This describes the API in Swagger 2, an older form I can't read. I read OpenAPI 3 and later"
        raise NotAnApiError(why)
    if not str(document.get("openapi", "")).startswith("3.") or not isinstance(document.get("paths"), dict):
        return None
    return _Reader(document, address).read()


def _loaded(text: str) -> Any:  # noqa: ANN401
    try:
        return json.loads(text)
    except ValueError, RecursionError:
        pass
    if "openapi" not in text and "swagger" not in text:
        return None
    try:
        # The safe one makes nothing but plain values
        return yaml.load(text, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))  # noqa: S506
    except yaml.YAMLError, ValueError, RecursionError:
        return None


@dataclass(frozen=True)
class _Operation:
    path: str
    method: str
    # What the path says for all of its operations
    shared: dict[str, Any]
    says: dict[str, Any]


@dataclass
class _Reader:
    document: Mapping[str, Any]
    address: str | None
    taken: set[str] = field(default_factory=set)
    key: ApiKey | None = None

    def read(self) -> Proposal:
        self.key = self._key()
        tools, routes, left_out = [], [], 0
        for each in self._operations():
            try:
                base = self._base(each.says, each.shared)
                routes.append(f"{each.method} {base.rstrip('/')}{each.path}")
                tools.append(as_tool(self._described(base, each)))
            except _Unusable, ValueError:  # pydantic's too
                left_out += 1
        return proposed(tools, routes, self.key, left_out=left_out)

    def _operations(self) -> Iterator[_Operation]:
        for path, item in self.document["paths"].items():
            shared = resolved(self.document, item)
            for name, operation in shared.items():
                if name in _METHODS and isinstance(operation, dict):
                    yield _Operation(str(path), _METHODS[name], shared, operation)

    def _base(self, *closest: Mapping[str, Any]) -> str:
        for each in (*closest, self.document):
            servers = each.get("servers")
            if isinstance(servers, list) and servers and isinstance(first := servers[0], dict):
                return self._address(first)
        return self._absolute("/")

    def _address(self, server: Mapping[str, Any]) -> str:
        url, variables = str(server.get("url", "")), server.get("variables")
        for name, about in variables.items() if isinstance(variables, dict) else ():
            if isinstance(about, dict) and "default" in about:
                url = url.replace(f"{{{name}}}", str(about["default"]))
        return self._absolute(url)

    def _absolute(self, url: str) -> str:
        whole = urljoin(self.address, url) if self.address else url
        if not whole.startswith("https://") or "{" in whole:
            raise _Unusable
        return whole

    def _described(self, base: str, found: _Operation) -> Described:
        operation, method, path = found.says, found.method, found.path
        parameters, fields = self._parameters(found)
        body, about = self._body(operation) if method != "GET" else (None, {})
        needed = [each.argument for each in parameters if each.required]
        if body is not None:
            fields[BODY] = about
            needed += [BODY] if resolved(self.document, operation.get("requestBody")).get("required") is True else []
        try:
            request = ApiRequest(
                method=method,  # pyright: ignore[reportArgumentType] - one of `_METHODS`, checked again
                base=base,
                path=path,
                parameters=tuple(parameters),
                body=body,
            )
        except ValidationError:
            raise _Unusable from None
        name = operation.get("operationId")
        title, more = (str(operation.get(each) or "") for each in ("summary", "description"))
        return Described(
            name=named(name if isinstance(name, str) else None, method, path, self.taken),
            own_name=name if isinstance(name, str) else None,
            title=title or (str(name) if name else f"{method} {path}"),
            description=more or title,
            input={"type": "object", "properties": fields, "required": needed, "additionalProperties": False},
            request=request,
        )

    def _parameters(self, operation: _Operation) -> tuple[list[Parameter], dict[str, Any]]:
        """The operation's own win over those its path shares."""
        both: dict[tuple[str, str], dict[str, Any]] = {}
        for listed in (operation.shared.get("parameters"), operation.says.get("parameters")):
            for each in listed if isinstance(listed, list) else ():
                about = resolved(self.document, each)
                both[str(about.get("name")), str(about.get("in"))] = about
        found, fields = list[Parameter](), dict[str, Any]()
        for (name, at), about in both.items():
            if at == "header" and name.lower() in _NOT_PARAMETERS:
                continue
            parameter = _parameter(name, at, about, {each.argument for each in found})
            if parameter is None or _holds(self.key, parameter):
                # What it can do without. A key's own place is filled with the key
                if about.get("required") is True and not _holds(self.key, parameter):
                    raise _Unusable
                continue
            schema = written_out(self.document, about.get("schema") or _content(about)[1])
            if isinstance(words := about.get("description"), str):
                schema["description"] = words[:300]
            found.append(parameter)
            fields[parameter.argument] = schema
        return found, fields

    def _body(self, operation: Mapping[str, Any]) -> tuple[Any, dict[str, Any]]:
        asked = resolved(self.document, operation.get("requestBody"))
        kind, schema = _content(asked)
        form = "json" if kind == "application/json" or kind.endswith("+json") else _FORMS.get(kind)
        if form is None:
            if asked.get("required") is True:
                raise _Unusable
            return None, {}
        return form, written_out(self.document, schema)

    def _key(self) -> ApiKey | None:
        """The first way it names that is a key. A token of a sign-in is given as one, by hand."""
        components = self.document.get("components")
        schemes = components.get("securitySchemes") if isinstance(components, dict) else None
        if not isinstance(schemes, dict) or not schemes:
            return None
        wanted = [name for name in self._wanted() if name in schemes]
        for name in wanted or schemes:
            if (key := _key_of(resolved(self.document, schemes[name]))) is not None:
                return key
        why = "This API takes its key in a way I can't send, such as a cookie"
        raise NotAnApiError(why)

    def _wanted(self) -> list[str]:
        asked = [self.document.get("security"), *(each.says.get("security") for each in self._operations())]
        return [
            str(name)
            for each in asked
            if isinstance(each, list)
            for one in each
            if isinstance(one, dict)
            for name in one
        ]


def _key_of(scheme: Mapping[str, Any]) -> ApiKey | None:
    kind, at = scheme.get("type"), scheme.get("in")
    try:
        if kind == "http" and str(scheme.get("scheme", "")).lower() == "basic":
            return ApiKey(at="basic")
        if kind in {"http", "oauth2", "openIdConnect"}:
            return ApiKey()
        if kind == "apiKey" and at in {"header", "query"}:
            return ApiKey(at="header" if at == "header" else "query", name=str(scheme.get("name")), prefix="")
    except ValidationError:
        return None
    return None


def _holds(key: ApiKey | None, parameter: Parameter | None) -> bool:
    if key is None or parameter is None or parameter.at is Place.PATH:
        return False
    place = Place.QUERY if key.at == "query" else Place.HEADER
    return parameter.at is place and parameter.name.lower() == key.name.lower()


def _parameter(name: str, at: str, about: Mapping[str, Any], taken: set[str]) -> Parameter | None:
    """None: it can't be sent, or may say something else than what was picked."""
    if at not in set(Place):
        return None
    argument = name if name not in {*taken, BODY} else f"{name}_in_{at}"
    style = Style.REPEATED
    if "content" in about:
        style = Style.JSON
    elif about.get("style") == "deepObject":
        style = Style.DEEP
    elif about.get("explode") is False:
        style = Style.COMMAS
    needed = about.get("required") is True or at == Place.PATH
    try:
        found = Parameter(argument=argument, name=name, at=Place(at), style=style, required=needed)
    except ValidationError:
        return None
    return None if leads_elsewhere(found) else found


def _content(about: Mapping[str, Any]) -> tuple[str, Any]:
    """The first kind Jess can send, with its schema."""
    content = about.get("content")
    kinds = (
        {str(kind).partition(";")[0].strip().lower(): each for kind, each in content.items()}
        if isinstance(content, dict)
        else {}
    )
    best = sorted(kinds, key=lambda kind: (not kind.endswith("json"), kind not in _FORMS))
    first = best[0] if best else ""
    return first, kinds[first].get("schema") if first and isinstance(kinds[first], dict) else None
