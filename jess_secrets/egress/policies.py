"""
What a run may reach, in the proxy's own terms (tech §1.4): the answer to "what may this token do?".

iron-proxy reads three lists: `rules`, the only addresses it lets the run ask for; `secrets`, what it puts in the place
of what; and `transforms`, unused. A request goes through the rules, then through every entry of `secrets` whose rules
match it, in order. What the entries here do, for each key:

1. At the key's hosts, inside TLS alone, the placeholder becomes a stage value nobody but `secrets` and the proxy knows.
2. At the key's hosts, the stage value becomes the key, and a request without it is refused. So a request without the
   right placeholder is, and so is one over plain HTTP, where the key would travel in clear: iron-proxy's own
   `require_tls` would send that one on without the key instead.
3. At the run's other hosts, neither the key nor its placeholder goes out. A service may answer with a redirect that
   repeats the key. In a header each becomes a line break, with which the proxy can't send the request; in an address,
   the word "removed". The key is looked for by its longest part that reads the same however an address is written.

Opening a tunnel is a request too, `CONNECT`: `methods` keeps it out of these, as no placeholder can be in it yet. A run
with named hosts may use these methods and that one alone, so no other escapes them.
"""

import hashlib
import json
import re
from dataclasses import dataclass, field
from uuid import UUID

from jess_secrets.errors import EgressNotAllowedError
from shared.egress_contract import Reach

type Rules = list[dict[str, object]]

_HTTPS_PORT = 443
_METHODS = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "QUERY"]
# Written the same in an address and out of it, which the proxy needs to find a value there
_SAME_IN_ADDRESSES = re.compile(r"[A-Za-z0-9._~-]+")
# A shorter part could be found in what isn't the key
_SHORTEST_PART = 12


@dataclass(frozen=True)
class GivenKey:
    """A key given to a run, with what stands for it."""

    secret_id: UUID
    connection: str
    placeholder: str = field(repr=False)
    stage: str = field(repr=False)


@dataclass(frozen=True)
class OpenedKey:
    given: GivenKey
    value: str = field(repr=False)
    allowed_hosts: frozenset[str]


def config_for(reach: Reach, hosts: list[str], keys: list[OpenedKey]) -> dict[str, object]:
    """The proxy's config for a run. Raises `EgressNotAllowedError` for a key it can't keep to the hosts that may get it."""
    secrets = [entry for key in keys for entry in _entries(key, hosts)]
    # Always there: without `rules`, the proxy would let everything through
    rules: Rules = [{"host": "*"}] if reach is Reach.EXTERNAL else [rule for host in hosts for rule in _allowed(host)]
    config: dict[str, object] = {"rules": rules, "secrets": secrets, "transforms": []}
    digest = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()
    return {"config_hash": f"sha256:{digest}", **config}


def _entries(key: OpenedKey, hosts: list[str]) -> list[dict[str, object]]:
    its = [host for host in hosts if host in key.allowed_hosts]
    others = [host for host in hosts if host not in key.allowed_hosts]
    if not its:
        raise EgressNotAllowedError
    given = key.given
    entries = [
        _swap(given.placeholder, given.stage, _inside_tls(its), in_address=True),
        _swap(given.stage, key.value, _at(its), in_address=True, require=True),
    ]
    if others:
        for secret in (_found_by(key.value), given.placeholder):
            entries.append(_swap(secret, "\n", _at(others), in_address=False))
            entries.append(_swap(secret, "removed", _at(others), in_address=True))
    return entries


def _found_by(value: str) -> str:
    part = max(_SAME_IN_ADDRESSES.findall(value), key=len, default="")
    if len(part) < _SHORTEST_PART:
        raise EgressNotAllowedError
    return part


def _swap(old: str, new: str, rules: Rules, *, in_address: bool, require: bool = False) -> dict[str, object]:
    return {
        "source": {"type": "control_plane", "value": new},
        # No header named: all of them
        "replace": {"proxy_value": old, "match_path": in_address, "match_query": in_address, "require": require},
        "rules": rules,
    }


def _allowed(host: str) -> Rules:
    name, port = _split(host)
    return [{"host": name, "ports": [port], "methods": [*_METHODS, "CONNECT"]}]


def _at(hosts: list[str]) -> Rules:
    """Every request but a tunnel's opening, which is in clear. One asked for inside a tunnel is a request too."""
    in_clear: Rules = [{"host": name, "ports": [port], "methods": _METHODS} for name, port in map(_split, hosts)]
    return in_clear + _inside_tls(hosts)


def _inside_tls(hosts: list[str]) -> Rules:
    return [{"host": name, "ports": [port], "require_tls": True} for name, port in map(_split, hosts)]


def _split(host: str) -> tuple[str, int]:
    name, _, port = host.partition(":")
    return name, int(port) if port else _HTTPS_PORT
