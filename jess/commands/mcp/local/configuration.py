"""
The `mcpServers` configuration other assistants take, pasted as it is (tech §5.2), read without a model.

Of a server made for one's own computer it takes the package and never the command: what runs is what the package index
has, at a version you accept. What can't work in the sandbox is said, one reason for each server.
"""

import json
import re
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Literal
from urllib.parse import urlsplit

from pydantic import TypeAdapter, ValidationError

from jess.commands.layer import CommandError
from jess.commands.library.published import BadRequirementError, name_of
from jess.commands.mcp.pins import one_line
from shared.addresses import https_address
from shared.mcp_contract import MOST_HOSTS, MOST_KEYS, Variable
from shared.secrets_contract import Host

type Ecosystem = Literal["python", "node"]
_MOST_SERVERS, _MOST_ARGUMENTS, _LONGEST_VALUE, _LONGEST_NAME = 20, 50, 4000, 214
# An option of a launcher that takes a value, and means nothing in the sandbox or is read apart
_WITH_VALUE = {"--python", "-p", "--from", "--package", "--spec"}
_NPM = re.compile(r"(@[a-z0-9~-][a-z0-9._~-]*/)?[a-z0-9~-][a-z0-9._~-]*", re.ASCII)
_NPM_VERSION = re.compile(r"[\^~]?[0-9][A-Za-z0-9.+-]{0,60}|latest", re.ASCII)
_KEY_NAME = re.compile(
    r"(KEY|TOKEN|SECRET|PASSWORD|PASSWD|PAT|CREDENTIALS?|AUTH|BEARER|COOKIE)(_?[0-9]+|_ID)?$", re.IGNORECASE
)
# What a page writes where yours goes
_EXAMPLE = re.compile(r"\s*|<.*>|\$?\{.*\}|.*\byour?\b.*|.*your[-_ ].*|[xX*.]+", re.IGNORECASE)
_KEY_VALUE = re.compile(
    r"(sk|pk|rk|gh[pousr]|github_pat|xox[a-z]|glpat|AKIA|ya29|eyJ)[-_A-Za-z0-9.]{12,}|(?=[^0-9]*[0-9])(?=[^A-Za-z]*[A-Za-z])[A-Za-z0-9_-]{32,}"
)
# A file or a folder of the computer it was made for
_A_PATH = re.compile(r"~|/(?!/)|\.{1,2}([/\\]|$)|[A-Za-z]:[/\\]|\\\\|file:|\$\{?(HOME|USERPROFILE)")
_VARIABLE, _HOST = TypeAdapter(Variable), TypeAdapter(Host)


class CannotRun(StrEnum):
    """Why a server of a configuration can't be connected from it. In the API: never rename one."""

    # It is reached by its address, not run
    ON_THE_WEB = "on_the_web"
    # What it runs, or what it works on, is on your computer
    YOUR_FILES = "your_files"
    # It needs Docker, which code in the sandbox never gets
    DOCKER = "docker"
    # Not a package of Python's index or Node's, started in a way Jess knows
    UNKNOWN_COMMAND = "unknown_command"
    # A key in its command, where no placeholder is swapped
    KEY_IN_COMMAND = "key_in_command"
    TOO_MANY = "too_many"


class NotAConfigurationError(CommandError):
    status = 422
    code = "not_a_configuration"

    def __init__(self) -> None:
        super().__init__("This isn't a configuration of MCP servers, such as other assistants take")


@dataclass(frozen=True)
class Refused:
    name: str
    why: CannotRun


@dataclass(frozen=True)
class Found:
    """One to run. `keys`: their values, for the vault alone, never kept nor shown. Empty: you type it in."""

    name: str
    ecosystem: Ecosystem
    package: str
    asked: str
    program: str | None
    arguments: tuple[str, ...]
    variables: dict[str, str]
    hosts: tuple[str, ...]
    keys: dict[str, str] = field(repr=False)


@dataclass(frozen=True)
class _Package:
    ecosystem: Ecosystem
    name: str
    asked: str
    program: str | None
    arguments: tuple[str, ...]


class _CannotRunError(Exception):
    def __init__(self, why: CannotRun) -> None:
        super().__init__(why)
        self.why = why


def read_configuration(text: str) -> list[Found | Refused]:
    """In its order. NotAConfigurationError never quotes it: it may hold keys."""
    try:
        said = json.loads(text)
    except ValueError, RecursionError:
        raise NotAConfigurationError from None
    servers = _servers_in(said)
    if not servers or len(servers) > _MOST_SERVERS:
        raise NotAConfigurationError
    return [_read(one_line(name)[:60] or "Server", server) for name, server in servers.items()]


def _servers_in(said: object) -> dict[str, dict[str, Any]]:
    """Those of the file, of its `mcp` part, or one alone."""
    if not isinstance(said, dict):
        return {}
    for part in (said, said.get("mcp")):
        held = (part.get("mcpServers") or part.get("servers")) if isinstance(part, dict) else None
        if isinstance(held, dict):
            return {name: server for name, server in held.items() if isinstance(server, dict)}
    if "command" in said or "url" in said:
        return {str(said.get("name") or "Server"): said}
    return {
        name: each for name, each in said.items() if isinstance(each, dict) and ("command" in each or "url" in each)
    }


def _read(name: str, server: dict[str, Any]) -> Found | Refused:
    try:
        return _found(name, server)
    except _CannotRunError as error:
        return Refused(name, error.why)


def _found(name: str, server: dict[str, Any]) -> Found:
    if "command" not in server:
        raise _CannotRunError(CannotRun.ON_THE_WEB if "url" in server else CannotRun.UNKNOWN_COMMAND)
    package = _package_of([str(server["command"]), *_texts(server.get("args"))])
    if any(_is_path(each) for each in package.arguments):
        raise _CannotRunError(CannotRun.YOUR_FILES)
    if any(_KEY_VALUE.fullmatch(each.rpartition("=")[2]) for each in package.arguments):
        raise _CannotRunError(CannotRun.KEY_IN_COMMAND)
    variables, keys = _environment(server.get("env"))
    return Found(
        name=name,
        ecosystem=package.ecosystem,
        package=package.name,
        asked=package.asked,
        program=package.program,
        arguments=package.arguments,
        variables=variables,
        hosts=_hosts_in([*package.arguments, *variables.values()]),
        keys=keys,
    )


def _texts(said: object) -> list[str]:
    if said is None:
        return []
    fits = isinstance(said, list) and len(said) <= _MOST_ARGUMENTS
    if not fits or not all(isinstance(each, str | int | float) and _is_plain(str(each)) for each in said):  # type: ignore[union-attr]
        raise _CannotRunError(CannotRun.TOO_MANY)
    return [str(each) for each in said]  # type: ignore[union-attr]


def _package_of(words: list[str]) -> _Package:
    command = re.split(r"[/\\]", words[0])[-1].lower().removesuffix(".exe").removesuffix(".cmd")
    rest = words[1:]
    if command == "cmd" and [each.lower() for each in rest[:1]] == ["/c"] and len(rest) > 1:
        return _package_of(rest[1:])
    if command in {"docker", "podman"}:
        raise _CannotRunError(CannotRun.DOCKER)
    if (command, rest[:2]) == ("uv", ["tool", "run"]):
        return _python(rest[2:])
    if command == "uvx":
        return _python(rest)
    if command == "pipx" and rest[:1] == ["run"]:
        return _python(rest[1:])
    if command in {"npx", "bunx"}:
        return _node(rest)
    if (command, rest[:1]) in {("npm", ["exec"]), ("pnpm", ["dlx"]), ("yarn", ["dlx"])}:
        return _node(rest[1:])
    # Of its own: a program or a script that you have
    own = command in {"python", "python3", "node", "uv", "deno", "bun", "sh", "bash", "java"} or _is_path(words[0])
    raise _CannotRunError(CannotRun.YOUR_FILES if own else CannotRun.UNKNOWN_COMMAND)


def _python(words: list[str]) -> _Package:
    named, first, arguments = _launched(words)
    asked = named or first
    if (at := re.fullmatch(r"([^@\s]+)@([^@\s/]+)", asked)) is not None:
        asked = at[1] if at[2] == "latest" else f"{at[1]}=={at[2]}"
    try:
        name = name_of(asked)
    except BadRequirementError:
        raise _CannotRunError(CannotRun.YOUR_FILES if _is_path(asked) else CannotRun.UNKNOWN_COMMAND) from None
    return _Package("python", name, asked, first if named else None, arguments)


def _node(words: list[str]) -> _Package:
    named, first, arguments = _launched(words)
    asked = named or first
    at = asked.find("@", 1)
    name, version = (asked, "") if at < 0 else (asked[:at], asked[at + 1 :])
    if not _NPM.fullmatch(name) or (version and not _NPM_VERSION.fullmatch(version)) or len(asked) > _LONGEST_NAME:
        raise _CannotRunError(CannotRun.YOUR_FILES if _is_path(asked) else CannotRun.UNKNOWN_COMMAND)
    return _Package("node", name, name if version == "latest" else asked, first if named else None, arguments)


def _launched(words: list[str]) -> tuple[str | None, str, tuple[str, ...]]:
    """The package its launcher is told by an option, the word it starts, and what comes after."""
    named, left = None, list(words)
    while left and left[0].startswith("-"):
        option, given, value = left.pop(0).partition("=")
        if option == "--":
            break
        if option in _WITH_VALUE and not given:
            if not left:
                break
            value = left.pop(0)
        if option in {"--from", "--package", "--spec"} or (option == "-p" and not re.fullmatch(r"[0-9.]+", value)):
            named = value
        elif option not in {"--python", "-p", "-y", "--yes", "-q", "--quiet", "--isolated", "--refresh"}:
            raise _CannotRunError(CannotRun.UNKNOWN_COMMAND)
    if not left:
        raise _CannotRunError(CannotRun.UNKNOWN_COMMAND)
    return named, left[0], tuple(left[1:])


def _environment(said: object) -> tuple[dict[str, str], dict[str, str]]:
    """Its plain variables, and its keys."""
    variables, keys = dict[str, str](), dict[str, str]()
    if said is not None and not isinstance(said, dict):
        raise _CannotRunError(CannotRun.UNKNOWN_COMMAND)
    for name, given in (said or {}).items():
        value = str(given)
        try:
            _VARIABLE.validate_python(name)
        except ValidationError:
            raise _CannotRunError(CannotRun.UNKNOWN_COMMAND) from None
        if not _is_plain(value):
            raise _CannotRunError(CannotRun.TOO_MANY)
        if _KEY_NAME.search(name) or _KEY_VALUE.fullmatch(value) or _has_password(value):
            keys[name] = "" if _EXAMPLE.fullmatch(value) else value
        elif _is_path(value) and name not in {"PATH", "HOME"}:
            raise _CannotRunError(CannotRun.YOUR_FILES)
        else:
            variables[name] = value
    if len(variables) > _MOST_ARGUMENTS or len(keys) > MOST_KEYS:
        raise _CannotRunError(CannotRun.TOO_MANY)
    return variables, keys


def _hosts_in(texts: list[str]) -> tuple[str, ...]:
    """Those its own configuration names: what it reaches from the start, which its card shows."""
    found = dict[str, None]()
    for each in texts:
        try:
            found[_HOST.validate_python(https_address(each.rpartition("=")[2])[1])] = None
        except ValueError:
            continue
    return tuple(found)[:MOST_HOSTS]


def _is_path(text: str) -> bool:
    return _A_PATH.match(text.rpartition("=")[2]) is not None


def _is_plain(text: str) -> bool:
    return len(text) <= _LONGEST_VALUE and "\0" not in text


def _has_password(value: str) -> bool:
    try:
        return "://" in value and urlsplit(value).password is not None
    except ValueError:
        return False
