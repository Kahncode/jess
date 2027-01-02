"""
What a run may reach, in the proxy's own terms (tech §1.4): the answer to "what may this token do?".

iron-proxy reads three lists: `rules`, the only addresses it lets the run ask for; `secrets`, what it puts in the place
of what; and `transforms`, unused. A request goes through the rules, then through every entry of `secrets` whose rules
match it, in order. What the entries here do, for each key:

1. At the key's hosts, inside TLS alone, the placeholder becomes a stage value nobody but `secrets` and the proxy knows.
2. At the key's hosts, the stage value becomes the key, and a request without it is refused. So a request without the
   right placeholder is, and so is one over plain HTTP, where the key would travel in clear: iron-proxy's own
   `require_tls` would send that one on without the key instead.

A run with a key has no other host than those the key may go to (D174). A service may repeat the key in its answer, a
redirect's address for one, and the proxy can't find it again in every form a request may then hold it in.

Opening a tunnel is a request too, `CONNECT`: `methods` keeps it out of these, as no placeholder can be in it yet. A run
with named hosts may use these methods and that one alone, so no other escapes them.
"""

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from uuid import UUID

from jess_secrets.errors import EgressNotAllowedError
from shared.egress_contract import Reach

type Rules = list[dict[str, object]]

_HTTP_PORT, _HTTPS_PORT = 80, 443
_METHODS = ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "QUERY"]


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


def config_for(reach: Reach, hosts: list[str], keys: list[OpenedKey], domains: Sequence[str] = ()) -> dict[str, object]:
    """The proxy's config for a run. Raises `EgressNotAllowedError` for a key that may not go to all of the run's hosts."""
    secrets = [entry for key in keys for entry in _entries(key, hosts)]
    # Always there: without `rules`, the proxy would let everything through
    rules: Rules = [{"host": "*"}] if reach is Reach.EXTERNAL else [rule for host in hosts for rule in _allowed(host)]
    rules += [rule for domain in domains for rule in _all_of(domain)]
    config: dict[str, object] = {"rules": rules, "secrets": secrets, "transforms": []}
    digest = hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()
    return {"config_hash": f"sha256:{digest}", **config}


def _entries(key: OpenedKey, hosts: list[str]) -> list[dict[str, object]]:
    if not key.allowed_hosts.issuperset(hosts):
        raise EgressNotAllowedError
    given = key.given
    return [
        _swap(given.placeholder, given.stage, _inside_tls(hosts)),
        _swap(given.stage, key.value, _at(hosts), require=True),
    ]


def _swap(old: str, new: str, rules: Rules, *, require: bool = False) -> dict[str, object]:
    return {
        "source": {"type": "control_plane", "value": new},
        # No header named: all of them
        "replace": {"proxy_value": old, "match_path": True, "match_query": True, "require": require},
        "rules": rules,
    }


def _allowed(host: str) -> Rules:
    name, port = _split(host)
    return [{"host": name, "ports": [port], "methods": [*_METHODS, "CONNECT"]}]


def _all_of(domain: str) -> Rules:
    """It and every host under it, at the web's ports."""
    ports, methods = [_HTTP_PORT, _HTTPS_PORT], [*_METHODS, "CONNECT"]
    return [{"host": name, "ports": ports, "methods": methods} for name in (domain, f"*.{domain}")]


def _at(hosts: list[str]) -> Rules:
    """Every request but a tunnel's opening, which is in clear. One asked for inside a tunnel is a request too."""
    in_clear: Rules = [{"host": name, "ports": [port], "methods": _METHODS} for name, port in map(_split, hosts)]
    return in_clear + _inside_tls(hosts)


def _inside_tls(hosts: list[str]) -> Rules:
    return [{"host": name, "ports": [port], "require_tls": True} for name, port in map(_split, hosts)]


def _split(host: str) -> tuple[str, int]:
    name, _, port = host.partition(":")
    return name, int(port) if port else _HTTPS_PORT
