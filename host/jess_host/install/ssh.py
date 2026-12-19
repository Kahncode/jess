"""
Public SSH: whether the internet reaches it, and how to close it (tech §1.9).

The installer closes it only with ufw, and only after you confirmed, from a second session, that you can log in over
Tailscale: closing it otherwise could lock you out of your own server.
"""

from dataclasses import dataclass
from enum import StrEnum

from jess_host.install.actions import Action, Run
from jess_host.install.server import Facts, UfwRule

_OPEN = ("ALLOW", "LIMIT")
_SSH_APPS = ("OpenSSH",)


class Exposure(StrEnum):
    CLOSED = "closed"  # SSH listens on this server or the tailnet only, or the firewall refuses it
    OPEN = "open"  # ufw has rules that open it to anyone: the installer can close them
    NO_FIREWALL = "no-firewall"  # open, and no firewall is on: turn ufw on first
    UNKNOWN = "unknown"  # another firewall is on, which the installer doesn't read


@dataclass(frozen=True)
class SshState:
    exposure: Exposure
    rules: tuple[UfwRule, ...] = ()  # the ufw rules that open it


def ssh_state(facts: Facts) -> SshState:
    if not facts.ssh_ports:
        return SshState(Exposure.CLOSED)
    firewall = facts.firewall
    if firewall.kind == "firewalld":
        return SshState(Exposure.UNKNOWN)
    if firewall.kind != "ufw":
        return SshState(Exposure.NO_FIREWALL)
    if firewall.default_incoming == "allow":
        return SshState(Exposure.NO_FIREWALL)
    rules = tuple(rule for rule in firewall.rules if _opens_ssh(rule, facts.ssh_ports))
    return SshState(Exposure.OPEN, rules) if rules else SshState(Exposure.CLOSED)


def _opens_ssh(rule: UfwRule, ports: tuple[int, ...]) -> bool:
    if " on " in rule.to or not rule.action.startswith(_OPEN) or not rule.source.startswith("Anywhere"):
        return False
    names = {*_SSH_APPS, *(str(port) for port in ports), *(f"{port}/tcp" for port in ports)}
    return rule.to in names


def close(state: SshState, ports: tuple[int, ...]) -> list[Action]:
    """Let SSH in over the tailnet, then delete the rules that open it to anyone, IPv4 and IPv6 alike."""
    actions: list[Action] = [
        Run(
            f"Allow SSH on port {port} over the tailnet",
            ("ufw", "allow", "in", "on", "tailscale0", "to", "any", "port", str(port), "proto", "tcp"),
        )
        for port in ports
    ]
    seen: set[tuple[str, str]] = set()
    for rule in state.rules:
        verb = rule.action.split()[0].lower()
        if (verb, rule.to) in seen:
            continue
        seen.add((verb, rule.to))
        actions.append(Run(f"Close SSH to the internet ({rule.to})", ("ufw", "delete", verb, rule.to)))
    return actions
