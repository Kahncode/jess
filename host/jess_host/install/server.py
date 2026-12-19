"""What the review looks at, read from the server. Each parser is a pure function of a command's output."""

import json
import re
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from jess_host.doctor.facts import is_loopback, is_tailnet
from jess_host.install.machine import Machine
from jess_host.install.platforms import Platform

_COSIGN_VERSION = re.compile(r"GitVersion:\s*v?(\d+)\.(\d+)\.(\d+)")
_SSH_PORT = 22


class Tool(StrEnum):
    WORKS = "works"
    MISSING = "missing"
    BROKEN = "broken"  # installed, but doesn't answer


@dataclass(frozen=True)
class Tailscale:
    installed: bool
    state: str | None = None  # BackendState: Running, NeedsLogin, Stopped… None when tailscaled doesn't answer
    dns_name: str | None = None  # this server's name on the tailnet, without the final dot

    @property
    def signed_in(self) -> bool:
        return self.state == "Running"


@dataclass(frozen=True)
class UfwRule:
    to: str  # "22/tcp", "OpenSSH", "Anywhere on tailscale0"; without " (v6)"
    action: str  # "ALLOW IN", "LIMIT IN", "DENY IN"…
    source: str  # "Anywhere", "203.0.113.4"…; without " (v6)"


@dataclass(frozen=True)
class Firewall:
    kind: str | None = None  # "ufw" or "firewalld" when one is active
    ufw_installed: bool = False
    default_incoming: str | None = None  # ufw's: deny, reject or allow
    rules: tuple[UfwRule, ...] = ()


@dataclass(frozen=True)
class Facts:
    platform: Platform
    docker: Tool
    docker_detail: str = ""
    tailscale: Tailscale = field(default_factory=lambda: Tailscale(installed=False))
    cosign_major: int | None = None
    firewall: Firewall = field(default_factory=Firewall)
    ssh_ports: tuple[int, ...] = ()  # the ports SSH listens on beyond this server and the tailnet
    security_updates: bool = False
    clock_synced: bool = False
    can_ntp: bool = True  # timedatectl can turn time sync on; false when no NTP service is installed
    swap_bytes: int = 0
    memory_bytes: int = 0
    disk_total: int = 0
    disk_free: int = 0


def gather(machine: Machine, platform: Platform, root: Path) -> Facts:
    docker, docker_detail = _docker(machine)
    meminfo = parse_meminfo(machine.read_text(Path("/proc/meminfo")) or "")
    synced, can_ntp = parse_timedatectl(machine.run(["timedatectl", "show"]).stdout)
    total, free = machine.disk_usage(root)
    return Facts(
        platform=platform,
        docker=docker,
        docker_detail=docker_detail,
        tailscale=read_tailscale(machine),
        cosign_major=parse_cosign_version(machine.run(["cosign", "version"]).stdout)
        if machine.which("cosign")
        else None,
        firewall=_firewall(machine),
        ssh_ports=public_ssh_ports(machine),
        security_updates=_security_updates(machine),
        clock_synced=synced,
        can_ntp=can_ntp,
        swap_bytes=meminfo.get("SwapTotal", 0),
        memory_bytes=meminfo.get("MemTotal", 0),
        disk_total=total,
        disk_free=free,
    )


def _docker(machine: Machine) -> tuple[Tool, str]:
    if machine.which("docker") is None:
        return Tool.MISSING, ""
    server = machine.run(["docker", "version", "--format", "{{.Server.Version}}"])
    if server.code != 0:
        return Tool.BROKEN, (server.stderr.strip().splitlines() or ["the Docker daemon doesn't answer"])[-1]
    compose = machine.run(["docker", "compose", "version", "--short"])
    if compose.code != 0:
        return Tool.BROKEN, "Docker Compose (the `docker compose` plugin) is missing"
    return Tool.WORKS, f"Docker {server.stdout.strip()}, Compose {compose.stdout.strip()}"


def read_tailscale(machine: Machine) -> Tailscale:
    if machine.which("tailscale") is None:
        return Tailscale(installed=False)
    status = machine.run(["tailscale", "status", "--json"])
    try:
        data = json.loads(status.stdout)
    except ValueError:
        return Tailscale(installed=True)
    dns_name = ((data.get("Self") or {}).get("DNSName") or "").rstrip(".") or None
    return Tailscale(installed=True, state=data.get("BackendState"), dns_name=dns_name)


def _firewall(machine: Machine) -> Firewall:
    if machine.which("ufw") is not None:
        firewall = parse_ufw_status(machine.run(["ufw", "status", "verbose"]).stdout)
        if firewall.kind:
            return firewall
    if machine.run(["systemctl", "is-active", "--quiet", "firewalld"]).code == 0:
        return Firewall(kind="firewalld", ufw_installed=machine.which("ufw") is not None)
    return Firewall(ufw_installed=machine.which("ufw") is not None)


def parse_ufw_status(text: str) -> Firewall:
    """`ufw status verbose`: active or not, the default for incoming connections, and the rules."""
    if not re.search(r"^Status: active", text, re.MULTILINE):
        return Firewall(ufw_installed=True)
    default = re.search(r"^Default: (\w+) \(incoming\)", text, re.MULTILINE)
    rules: list[UfwRule] = []
    in_rules = False
    for line in text.splitlines():
        if line.startswith("--"):
            in_rules = True
            continue
        columns = re.split(r"\s{2,}", line.strip())
        if in_rules and len(columns) >= 3:  # noqa: PLR2004 - to, action, from
            to, action, source = (column.removesuffix(" (v6)") for column in columns[:3])
            rules.append(UfwRule(to, action, source.split(" #")[0]))
    return Firewall("ufw", ufw_installed=True, default_incoming=default[1] if default else None, rules=tuple(rules))


def public_ssh_ports(machine: Machine) -> tuple[int, ...]:
    ports = {
        listener.port
        for listener in machine.listeners()
        if (listener.program == "sshd" or listener.port == _SSH_PORT)
        and not (is_loopback(listener.address) or is_tailnet(listener.address))
    }
    return tuple(sorted(ports))


def _security_updates(machine: Machine) -> bool:
    package = machine.run(["dpkg-query", "--show", "--showformat", "${db:Status-Status}", "unattended-upgrades"])
    if package.stdout.strip() != "installed":
        return False
    return parse_apt_config(machine.run(["apt-config", "dump"]).stdout).get("APT::Periodic::Unattended-Upgrade") == "1"


def parse_apt_config(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in text.splitlines():
        match = re.fullmatch(r'(\S+) "(.*)";', line.strip())
        if match:
            values[match[1]] = match[2]
    return values


def parse_timedatectl(text: str) -> tuple[bool, bool]:
    """(synchronised or syncing, can turn NTP on), from `timedatectl show`."""
    values = {key: value for key, _, value in (line.partition("=") for line in text.splitlines())}
    synced = values.get("NTPSynchronized") == "yes" or values.get("NTP") == "yes"
    return synced, values.get("CanNTP", "yes") == "yes"


def parse_meminfo(text: str) -> dict[str, int]:
    """/proc/meminfo, in bytes."""
    values: dict[str, int] = {}
    for line in text.splitlines():
        match = re.fullmatch(r"(\w+):\s+(\d+) kB", line.strip())
        if match:
            values[match[1]] = int(match[2]) * 1024
    return values


def parse_cosign_version(text: str) -> int | None:
    match = _COSIGN_VERSION.search(text)
    return int(match[1]) if match else None
