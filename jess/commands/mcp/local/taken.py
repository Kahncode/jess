"""What is taken from a pasted configuration (tech §5.2): servers to run or to reach, and why others can't be."""

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Literal

from jess.commands.layer import CommandError

type Ecosystem = Literal["python", "node"]


class CannotRun(StrEnum):
    """Why a server of a configuration can't be connected from it. In the API: never rename one."""

    # Its address isn't an HTTPS one of the public web
    ON_THE_WEB = "on_the_web"
    # What it runs, or what it works on, is on your computer
    YOUR_FILES = "your_files"
    # It needs Docker, which code in the sandbox never gets
    DOCKER = "docker"
    # Not a package of Python's index or Node's, started in a way Jess knows
    UNKNOWN_COMMAND = "unknown_command"
    # A key in its command, or inside a longer variable, where no placeholder can stand for it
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
class FoundOnTheWeb:
    """One to reach by its address. `key`: for the vault alone. None: it has none; empty: you type it in."""

    name: str
    address: str
    key_header: str = "Authorization"
    key_prefix: str = "Bearer "
    key: str | None = field(default=None, repr=False)
