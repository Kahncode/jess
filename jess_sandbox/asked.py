"""What Jess asks for a run, checked: the program, its environment and its limits."""

import json
import re
from dataclasses import dataclass, field, fields
from typing import Any, Self

# The names a run may be given, beside those `confine` sets. Any other is refused, never dropped in silence (tech §1.6)
ENVIRONMENT = frozenset({"LANG", "LC_ALL", "TZ"})
_VALUE = re.compile(r"[\w.@/+:-]{1,100}", re.ASCII)
# And what stands for a key (`secrets` makes it), under a name that says so: never a key itself
_KEY = re.compile(r"JESS_KEY(_[A-Z0-9_]{1,40})?")
_PLACEHOLDER = re.compile(r"jess-placeholder-[\w-]{20,80}", re.ASCII)
_TOKEN = re.compile(r"[\w.-]{1,4096}", re.ASCII)
_MOST_ARGUMENTS = 256
_ROUTES = frozenset({"direct", "home"})


class RefusedError(Exception):
    """The run can't be started as asked."""


@dataclass(frozen=True)
class Limits:
    seconds: float = 120
    memory_mb: int = 512
    # Processes and threads
    processes: int = 128
    # What it prints, both ways together
    output_kb: int = 1024
    # What its folders hold, /work and /tmp each
    files_mb: int = 256


MOST = Limits(seconds=1800, memory_mb=1024, processes=200, output_kb=10 * 1024, files_mb=512)


@dataclass(frozen=True)
class Asked:
    program: tuple[str, ...]
    environment: dict[str, str]
    limits: Limits
    for_chat: bool
    # The run's token for the proxy, which the program never sees. None: it has no network at all
    way_out: str | None = field(default=None, repr=False)
    # Which proxy its requests are taken to (`way_out.PROXIES`)
    route: str = "direct"
    # It is a browser's, which waits for the one place there is for one
    browser: bool = False

    @classmethod
    def read(cls, content: bytes) -> Self:
        try:
            said = json.loads(content)
            program, environment = said["program"], said.get("environment", {})
            limits, for_chat = _limits(said.get("limits", {})), said.get("for_chat", False)
            way_out, route = said.get("way_out"), said.get("route", "direct")
            browser = said.get("browser", False)
        except (ValueError, KeyError, TypeError, AttributeError) as error:
            msg = "not a run"
            raise RefusedError(msg) from error
        if not (isinstance(program, list) and program and len(program) <= _MOST_ARGUMENTS and all(map(_text, program))):
            msg = "no program, or one that isn't a list of words"
            raise RefusedError(msg)
        if not isinstance(environment, dict) or not isinstance(for_chat, bool) or not isinstance(browser, bool):
            msg = "not a run"
            raise RefusedError(msg)
        for name, value in environment.items():
            if not _given(name, value):
                msg = f"a run is never given the variable {name[:50]!r}, or not with that value"
                raise RefusedError(msg)
        if way_out is not None and not (_text(way_out) and _TOKEN.fullmatch(way_out)):
            msg = "not a token"
            raise RefusedError(msg)
        if not isinstance(route, str) or route not in _ROUTES:
            msg = "not a route"
            raise RefusedError(msg)
        return cls(tuple(program), environment, limits, for_chat, way_out, route, browser)


def _given(name: str, value: object) -> bool:
    if not isinstance(value, str):
        return False
    return bool(
        _PLACEHOLDER.fullmatch(value) if _KEY.fullmatch(name) else name in ENVIRONMENT and _VALUE.fullmatch(value)
    )


def _text(value: object) -> bool:
    return isinstance(value, str) and "\0" not in value


def _limits(said: dict[str, Any]) -> Limits:
    limits = Limits(**said)
    for each in fields(Limits):
        value, most = getattr(limits, each.name), getattr(MOST, each.name)
        whole = each.name != "seconds"
        if isinstance(value, bool) or not isinstance(value, int if whole else (int, float)) or not 0 < value <= most:
            msg = f"the limit {each.name} is over {most}, or not a number above 0"
            raise RefusedError(msg)
    return limits
