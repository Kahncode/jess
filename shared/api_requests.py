"""
The request an operation of an API makes, with the arguments a run gave (tech §5.8), and its key.

`secrets` writes it, from the operation it kept: nothing a run gives can make it another operation, or go to another
host. `jess` writes it too, only to say what is wrong before it asks. What is refused:

- an argument the operation doesn't have, or one it lacks;
- a value that would end its part of the path, climb out of it, or be decoded into one that does;
- a value that makes the path that of another operation: with `/notes/{id}`, an id `search` where `/notes/search` is one;
- `_method` in a body or a query, which some services read in the place of the method.
"""

import base64
import json
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote, unquote

import httpx2

from shared.addresses import https_address
from shared.api_contract import BODY, ApiKey, ApiRequest, Parameter, Place, Style, holes, is_method

_MOST_VALUE, _MOST_BODY, _MOST_ADDRESS = 4_000, 1_000_000, 8_000
# In a part of a path, also once it is decoded twice
_NOT_IN_A_PART = re.compile(r"[/\\%?#;\x00-\x1f\x7f]")
_KEY_OF_AN_OBJECT = re.compile(r"[A-Za-z0-9_.-]{1,100}")
# A shorter part of a basic sign-in is no secret: many APIs want an `x` for a password
_SHORT = 8


class BadArgumentsError(ValueError):
    """In words for the run: which argument, never its value."""


@dataclass(frozen=True)
class Composed:
    method: str
    url: httpx2.URL
    host: str
    headers: dict[str, str]
    body: bytes = field(default=b"", repr=False)


def composed(request: ApiRequest, arguments: dict[str, Any], routes: Iterable[str]) -> Composed:
    """Without its key. `routes`: every operation of the API."""
    known = {each.argument: each for each in request.parameters}
    if unknown := arguments.keys() - known.keys() - ({BODY} if request.body else set()):
        msg = f"It takes no {', '.join(sorted(unknown))[:_MOST_VALUE]}"
        raise BadArgumentsError(msg)
    given = {name: value for name, value in arguments.items() if value is not None and name in known}
    if missing := [name for name, each in known.items() if each.required and name not in given]:
        msg = f"It needs {', '.join(missing)}"
        raise BadArgumentsError(msg)
    path = _path(request, {known[name].name: value for name, value in given.items() if known[name].at is Place.PATH})
    _check_only_its_own(request, path, routes)
    query = "&".join(
        f"{quote(name, safe='')}={quote(value, safe='')}"
        for argument, each in given.items()
        if known[argument].at is Place.QUERY
        for name, value in _in_query(known[argument], each)
    )
    headers = {known[name].name: _header(name, each) for name, each in given.items() if known[name].at is Place.HEADER}
    base, host = https_address(request.base)
    prefix = base.raw_path.decode().rstrip("/")
    url = httpx2.URL(f"https://{base.netloc.decode()}{prefix}{path}{'?' if query else ''}{query}")
    # What was checked is what is called: the library may write an address otherwise
    if url.raw_path.decode().partition("?")[0] != f"{prefix}{path}" or len(str(url)) > _MOST_ADDRESS:
        msg = "These arguments don't fit in an address"
        raise BadArgumentsError(msg)
    body, kind = _body(request, arguments.get(BODY))
    return Composed(request.method, url, host, {"Accept": "application/json, */*;q=0.5", **headers, **kind}, body)


def with_key(sent: Composed, key: ApiKey, value: str) -> tuple[Composed, tuple[str, ...]]:
    """The request with its key, and every way the key is written in it, for an answer that repeats it."""
    if key.at == "query":
        written = quote(value, safe="")
        joined = "&" if sent.url.query else "?"
        url = httpx2.URL(f"{sent.url}{joined}{quote(key.name, safe='')}={written}")
        return Composed(sent.method, url, sent.host, sent.headers, sent.body), (value, written)
    if key.at == "basic":
        written = base64.b64encode(value.encode()).decode()
        name, text = "Authorization", f"Basic {written}"
        # Either half may be the key
        secrets = (value, written, *(each for each in value.partition(":") if len(each) >= _SHORT))
    else:
        name, text, secrets = key.name, f"{key.prefix}{value}", (value,)
    headers = {each: said for each, said in sent.headers.items() if each.lower() != name.lower()} | {name: text}
    return Composed(sent.method, sent.url, sent.host, headers, sent.body), secrets


def _path(request: ApiRequest, given: dict[str, Any]) -> str:
    parts = []
    for part in request.path.split("/"):
        for name in holes(part):
            value = _text(name, given.get(name))
            if not value or value != value.strip() or _NOT_IN_A_PART.search(value):
                msg = f"{name} can't be a part of an address: no /, \\, %, ?, # or ; in it, nor nothing"
                raise BadArgumentsError(msg)
            # One hole at a time, and what fills it holds none
            part = part.replace(f"{{{name}}}", quote(value, safe=""), 1)  # noqa: PLW2901
        if part in {".", ".."}:
            msg = "A part of an address can't be . or .."
            raise BadArgumentsError(msg)
        parts.append(part)
    return "/".join(parts)


def _check_only_its_own(request: ApiRequest, path: str, routes: Iterable[str]) -> None:
    """That no other operation, more exact than this one, is at the address it now has."""
    if not holes(request.path):
        return
    own = _parts(request.route)
    now = _parts(f"{request.method} {request.base.rstrip('/')}{path}")
    for route in routes:
        other = _parts(route)
        if other == own or len(other) != len(now) or not _is_at(other, now):
            continue
        if any(holes(mine) and _exactness(its) > _exactness(mine) for mine, its in zip(own, other, strict=True)):
            msg = "With these arguments, it would be another operation of this service"
            raise BadArgumentsError(msg)


def _parts(route: str) -> list[str]:
    return route.rstrip("/").split("/")


def _is_at(route: list[str], now: list[str]) -> bool:
    """Whatever the case of its letters: some services don't tell them apart."""
    return all(
        re.fullmatch(_pattern(each), unquote(part), re.IGNORECASE | re.DOTALL) is not None
        for each, part in zip(route, now, strict=True)
    )


def _pattern(part: str) -> str:
    filled = re.split(r"(\{[^{}/]+\})", part)
    return "".join(".+" if holes(each) else re.escape(unquote(each)) for each in filled)


def _exactness(part: str) -> tuple[bool, int]:
    """More of it is written out: `search` more than `{id}.json`, more than `{id}`."""
    found = holes(part)
    return (not found, len(part) - sum(len(each) + 2 for each in found))


def _text(name: str, value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str | int | float) and len(text := str(value)) <= _MOST_VALUE:
        return text
    msg = f"{name} is one short value"
    raise BadArgumentsError(msg)


def _header(name: str, value: object) -> str:
    text = _text(name, value)
    if not text.isascii() or not text.isprintable():
        msg = f"{name} is plain letters and signs"
        raise BadArgumentsError(msg)
    return text


def _in_query(parameter: Parameter, value: object) -> Iterator[tuple[str, str]]:
    name = parameter.name
    if parameter.style is Style.JSON:
        yield name, _text(name, json.dumps(value))
    elif isinstance(value, dict):
        if parameter.style is not Style.DEEP:
            msg = f"{name} is one value, or a list"
            raise BadArgumentsError(msg)
        yield from _nested(name, value)
    elif isinstance(value, list) and parameter.style is Style.COMMAS:
        yield name, _text(name, ",".join(_text(name, each) for each in value))
    elif isinstance(value, list):
        for each in value:
            yield name, _text(name, each)
    else:
        yield name, _text(name, value)


def _nested(name: str, value: object) -> Iterator[tuple[str, str]]:
    """name[key][0]=value, as forms and queries have it."""
    if isinstance(value, dict | list):
        for key, each in value.items() if isinstance(value, dict) else enumerate(value):
            if not _KEY_OF_AN_OBJECT.fullmatch(str(key)):
                msg = f"A name inside {name} can't be sent"
                raise BadArgumentsError(msg)
            yield from _nested(f"{name}[{key}]", each)
    elif value is not None:
        text = _long_text(value)
        yield name, text


def _long_text(value: object) -> str:
    return value if isinstance(value, str) else json.dumps(value)


def _body(request: ApiRequest, value: object) -> tuple[bytes, dict[str, str]]:
    if request.body is None or value is None:
        return b"", {}
    if isinstance(value, dict) and any(is_method(str(each)) for each in value):
        msg = "_method can't be sent"
        raise BadArgumentsError(msg)
    if request.body == "json":
        body, kind = json.dumps(value).encode(), "application/json"
    else:
        if not isinstance(value, dict) or not all(_KEY_OF_AN_OBJECT.fullmatch(str(each)) for each in value):
            msg = f"{BODY} is an object, with plain names"
            raise BadArgumentsError(msg)
        pairs = [pair for name, each in value.items() for pair in _nested(str(name), each)]
        body = "&".join(f"{quote(name, safe='')}={quote(text, safe='')}" for name, text in pairs).encode()
        kind = "application/x-www-form-urlencoded"
    if len(body) > _MOST_BODY:
        msg = f"{BODY} is too long"
        raise BadArgumentsError(msg)
    return body, {"Content-Type": kind}
