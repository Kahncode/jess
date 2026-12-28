"""
The sandbox's way out (tech §1.4, §1.18): what no run may reach, what `secrets` lets each reach, and who is on its networks.

The proxy enforces the first two; `tests/test_egress_proxy.py` tries it. Here, whether this server runs it as shipped.
"""

import ipaddress
import re
from pathlib import Path

from jess_host.doctor.checks.environment import holds_secret
from jess_host.doctor.core import Result, Status, check
from jess_host.doctor.facts import Container, Context, FactUnavailableError
from jess_host.install.layout import EGRESS_KEYS, RUN_TOKENS

_TOKEN = "config/secrets/egress_token"  # noqa: S105 - the file's name
# The release's files it mounts: in config/ on a server, in deploy/ for a stack run from the sources
_PROXY_CONFIG, _SHIPPED = "egress/config.yaml", ("egress/config.yaml", "egress/start.sh")
# Who may mount what opens the runs' TLS, passes for the proxy or signs a run's token. `egress-keys` makes two of them
_HOLDERS = {
    EGRESS_KEYS: {"egress", "egress-keys"},
    RUN_TOKENS: {"secrets", "egress-keys"},
    _TOKEN: {"egress", "secrets"},
}
# Who may be on each network, and whether it is closed to the internet
_NETWORKS = {
    "sandbox": ({"egress", "sandbox"}, True),
    "egress-secrets": ({"egress", "secrets"}, True),
    "egress-internet": ({"egress"}, False),
}
# One address or more of each kind no run may reach
_NEVER = {
    "private": ("10.0.0.1", "172.16.0.1", "172.31.255.254", "192.168.0.1", "fd00::1", "fec0::1"),
    "loopback": ("127.0.0.1", "127.255.255.254", "0.0.0.0", "::1", "::"),  # noqa: S104 - an address refused
    "link-local": ("169.254.0.1", "fe80::1"),
    "carrier-grade": ("100.64.0.1", "100.127.255.254"),
    "metadata": ("169.254.169.254", "100.100.100.200", "168.63.129.16", "192.0.0.192", "fd00:ec2::254", "fd20:ce::254"),
    "IPv4 written as IPv6": ("::7f00:1", "64:ff9b::a00:1", "64:ff9b:1::a00:1", "2002:a00:1::1", "2001::1"),
    "tailnet": ("100.101.102.103", "fd7a:115c:a1e0::1"),
}
_SERVICE = re.compile(r"^(?P<service>[a-z-]+?)-(?:\d+|run-[0-9a-f]+)$")
_LIST = re.compile(r"^ *upstream_deny_cidrs:(?P<items>(?:\n *(?:#.*|- .*))+)", re.MULTILINE)
_ITEM = re.compile(r'^ *- *"?(?P<range>[0-9a-fA-F.:/]+)"?', re.MULTILINE)


@check("egress", group="security")
def egress(context: Context) -> list[Result]:
    containers = context.jess_containers()
    services = {service_of(context, container): container for container in containers}
    if (proxy := services.get("egress")) is None:
        message = "The sandbox's proxy isn't there, so there was nothing to check, and no run has a way out."
        return [Result("egress", Status.WARNING, message, "Start it with `docker compose up --detach`.")]
    wrong = [*_open(context, proxy), *_shared(context, containers), *_networks(context)]
    return [_never_reached(context, proxy), _policies(context, services), _closed(wrong)]


def _closed(wrong: list[str]) -> Result:
    if not wrong:
        message = "The sandbox's proxy is alone on the way out, and its keys are its own."
        return Result("egress", Status.PASS, message)
    return Result("egress", Status.FAILURE, f"The sandbox's way out isn't closed in: {'; '.join(wrong)}.", _AS_SHIPPED)


_AS_SHIPPED = (
    "Put config/compose.yaml and config/egress/ back as the release has them (run the installer again), then recreate "
    "the containers with `docker compose up --detach`."
)


def service_of(context: Context, container: Container) -> str:
    """As Compose names it: the project, the service, then a number, or `run` and an id for a one-shot."""
    named = _SERVICE.match(container.name.removeprefix(f"{context.project}-"))
    return named["service"] if named else container.name


def _open(context: Context, proxy: Container) -> list[str]:
    own = {context.root / name for name in (EGRESS_KEYS, _TOKEN)}
    networks = {f"{context.project}_{name}" for name in _NETWORKS}
    wrong = [f"the proxy mounts {path}" for path in proxy.mounts if path not in own and not _shipped(path)]
    wrong += [f"the proxy can write {path}" for path in proxy.writable]
    wrong += [f"the proxy publishes port {port.host_port}" for port in proxy.ports]
    wrong += [f"the proxy is on the network {name}" for name in proxy.networks if name not in networks]
    wrong += [f"the proxy isn't on the network {name}" for name in sorted(networks) if name not in proxy.networks]
    # A setting there wins over the file's. The name alone: never the value
    return wrong + [
        f"{name} in the proxy's environment"
        for name, value in proxy.environment.items()
        if name.startswith(("IRON_", "OTEL_")) or name.upper().endswith("_PROXY") or holds_secret(name, value, [])
    ]


def _shared(context: Context, containers: list[Container]) -> list[str]:
    """Another container that mounts one of the keys, or a folder one is in."""
    return [
        f"{container.name} mounts {path}"
        for name, holders in _HOLDERS.items()
        for container in containers
        for path in container.mounts
        if service_of(context, container) not in holders
        and ((context.root / name).is_relative_to(path) or path.is_relative_to(context.root / name))
    ]


def _networks(context: Context) -> list[str]:
    wrong: list[str] = []
    for name, (allowed, internal) in _NETWORKS.items():
        network = context.host.network(f"{context.project}_{name}")
        if internal and not network.internal:
            wrong.append(f"the network {name} reaches the internet")
        wrong += [
            f"{each} is on the network {name}"
            for each in network.containers
            if service_of(context, Container(each)) not in allowed or not each.startswith(f"{context.project}-")
        ]
    return wrong


def _shipped(path: Path) -> bool:
    return "/".join(path.parts[-2:]) in _SHIPPED


def _never_reached(context: Context, proxy: Container) -> Result:
    config = next((path for path in proxy.mounts if "/".join(path.parts[-2:]) == _PROXY_CONFIG), None)
    listed = _LIST.search((context.host.read_text(config) if config else None) or "")
    try:
        ranges = [ipaddress.ip_network(each["range"]) for each in _ITEM.finditer(listed["items"] if listed else "")]
    except ValueError as error:
        msg = f"{_PROXY_CONFIG} lists a range that isn't one: {error}"
        raise FactUnavailableError(msg) from error
    reached = [
        kind
        for kind, addresses in _NEVER.items()
        if not all(any(ipaddress.ip_address(address) in each for each in ranges) for address in addresses)
    ]
    if reached:
        message = f"The sandbox's proxy doesn't refuse every address of these kinds: {', '.join(reached)}."
        return Result("egress:addresses", Status.FAILURE, message, _AS_SHIPPED)
    return Result(
        "egress:addresses", Status.PASS, "No run in the sandbox reaches this server, its network or a tailnet."
    )


def _policies(context: Context, services: dict[str, Container]) -> Result:
    if (secrets := services.get("secrets")) is None:
        msg = "Jess's secrets container isn't there: start Jess first"
        raise FactUnavailableError(msg)
    rules = context.host.egress_rules(secrets.name)
    if broken := [name for name, holds in rules.items() if not holds]:
        message = f"The rules for what a run may reach don't hold: {', '.join(broken)}."
        fix = "Go back to the release before with `sudo jess update --rollback`, and report it: this release has a bug."
        return Result("egress:policies", Status.FAILURE, message, fix)
    message = f"A run reaches only what it was given, and sees no key: {len(rules)} rules tried."
    return Result("egress:policies", Status.PASS, message)
